"""dossier.py — итоговое «Дело» по обращению: DJA-номер, PNG и HTML (v72).

Основание — архив пользователя «По новым документам.7z»: образец итогового
документа дела `Копия DJA-15112026-DG.docx` (Department of Justice of the
state of San Andreas, делопроизводство DJA-16112026DG-01, разделы I–VI,
включая «Материалы дела» со ссылками) и запрос ордера (см. `warrant_law`).
Решения пользователя: `after_stage3` (дело собирается после итогового
постановления этапа 3), `ai_like_now` (текст пишет ИИ по заявке, как
постановления), `system_browser` (читаемая страница дела — HTML-файл со
кликабельными ссылками, открывается системным браузером).

Ключевые элементы образца, которые живут и в нашем деле:

* номер делопроизводства `DJA-<ДДММГГГГ><инициалы прокурора>-<NN>`;
* «Дело направляется в: …» и строка «Обвиняемые: …»;
* I. ОБЩИЕ СВЕДЕНИЯ (орган, должностное лицо, дата и время возбуждения);
* II. ПРЕАМБУЛА (от первого лица прокурора);
* III. ХОД РАССЛЕДОВАНИЯ (хронология с датами и временем) + правовая оценка
  и позиция ОГП по наказанию;
* IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ (нормы и квалификация);
* V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ (сведения об обвиняемом, статьи, эпизоды с
  временем/местом/способом совершения);
* VI. МАТЕРИАЛЫ ДЕЛА — список ссылок (форум, видео, альбомы скриншотов);
* «Разработал / подпись / дата».

Оформление — НАШ стиль: бланк Офиса Генерального прокурора (герб, шапка,
выключка по ширине, колонтитул «стр. N из M»), а не вёрстка docx. В PNG
ссылки печатаются текстом (бумага не кликается), а рядом кладётся
`Дело-<номер>.html`, где каждая ссылка раздела VI — `<a href>`: это и есть
«читаемая страница Дела, чтобы в ней можно было открывать ссылки».
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path

import doc_render as render

#: Границы блока дела в ответе ИИ (как `===УТОЧНЕНИЕ ЭТАПА===` у уточнения).
DOSSIER_START = "===ДЕЛО==="
DOSSIER_END = "===КОНЕЦ ДЕЛА==="

#: Порядок разделов ответа ИИ: метка → ключ поля.
SECTIONS: tuple = (
    ("Номер делопроизводства:", "number"),
    ("Дело направляется в:", "directed"),
    ("Дата дела:", "date"),
    ("Обвиняемые:", "defendants"),
    ("I. ОБЩИЕ СВЕДЕНИЯ:", "general"),
    ("II. ПРЕАМБУЛА:", "preamble"),
    ("III. ХОД РАССЛЕДОВАНИЯ:", "course"),
    ("IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ:", "legal"),
    ("V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:", "indictment"),
    ("VI. МАТЕРИАЛЫ ДЕЛА:", "materials"),
    ("Разработал:", "author"),
)

#: Поля, которые приходят ОТ ИИ (пишутся в дело как есть, без пересчёта).
SECTION_KEYS: tuple = ("number", "directed", "date", "defendants", "general",
                       "preamble", "course", "legal", "indictment",
                       "materials", "author", "materials_links")

#: Разделы образца, без которых дело неполное (I–V).
REQUIRED_SECTIONS: tuple = ("general", "preamble", "course", "legal",
                            "indictment")

#: Заголовки разделов, которые печатаются жирным в PNG и <h2> в HTML.
SECTION_TITLES: dict = {
    "general": "I. ОБЩИЕ СВЕДЕНИЯ",
    "preamble": "II. ПРЕАМБУЛА",
    "course": "III. ХОД РАССЛЕДОВАНИЯ",
    "legal": "IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ",
    "indictment": "V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ",
    "materials": "VI. МАТЕРИАЛЫ ДЕЛА",
}

_LINK_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_NUMBER_RE = re.compile(r"^DJA-\d{8}[A-ZА-ЯЁ]{1,4}-\d{2}$", re.IGNORECASE)


def collect_links(*texts: str) -> list:
    """Ссылки из текстов дела (обращение, факты, ответы ИИ) без дублей."""
    seen: list = []
    for text in texts:
        for match in _LINK_RE.finditer(str(text or "")):
            link = match.group(0).rstrip(".,;:")
            if link not in seen:
                seen.append(link)
    return seen


def parse_dossier(text: str) -> dict:
    """Разбор блока `===ДЕЛО=== … ===КОНЕЦ ДЕЛА===` в словарь полей.

    Пустой словарь — блока нет или в нём ни одного раздела: заявка уходит
    повторно, а прокурор видит честный статус (как у кривого блока уточнения).
    Разделы многострочные: строки до следующей метки принадлежат текущему.
    """
    raw = str(text or "").replace("\r\n", "\n")
    start = raw.find(DOSSIER_START)
    if start < 0:
        return {}
    tail = raw[start + len(DOSSIER_START):]
    end = tail.find(DOSSIER_END)
    body = tail[:end] if end >= 0 else tail
    fields: dict = {key: "" for _label, key in SECTIONS}
    current = ""
    buffer: list = []
    for line in body.splitlines():
        stripped = line.strip()
        label = next((item for item in SECTIONS
                      if stripped.upper().startswith(item[0].upper())), None)
        if label:
            if current:
                fields[current] = "\n".join(buffer).strip()
            current = label[1]
            rest = stripped[len(label[0]):].strip()
            buffer = [rest] if rest else []
            continue
        if current:
            buffer.append(line.rstrip())
    if current:
        fields[current] = "\n".join(buffer).strip()
    if not any(fields.values()):
        return {}
    fields["materials_links"] = collect_links(fields.get("materials", ""))
    return fields


def dossier_number_ok(number: str) -> bool:
    """Номер делопроизводства похож на образец (`DJA-16112026DG-01`)."""
    return bool(_NUMBER_RE.match(str(number or "").strip()))


def check_dossier(fields: dict, case=None) -> list:
    """Замечания самопроверки итогового дела (v72).

    Пустой список — дело собрано по образцу `Копия DJA-15112026-DG.docx`:
    номер делопроизводства на месте, разделы I–V заполнены, ссылки из памяти
    дела попали в «VI. МАТЕРИАЛЫ ДЕЛА». Замечания не блокируют печать (дело
    уже напечатано и лежит в папке) — они пишутся в `Проверка дела.txt`,
    попадают в журнал (`gov.dossier.applied notes=N`) и в статус, чтобы
    прокурор видел, что поправить перед передачей дела.
    """
    notes: list = []
    number = str((fields or {}).get("number", "") or "").strip()
    if not number:
        notes.append("Номер делопроизводства пуст: в образце он вида "
                     "«DJA-16112026DG-01» (дата дела, инициалы прокурора, "
                     "порядковый номер).")
    elif not dossier_number_ok(number):
        notes.append(f"Номер делопроизводства «{number}» не похож на образец "
                     "«DJA-16112026DG-01».")
    missing = [SECTION_TITLES[key] for key in REQUIRED_SECTIONS
               if not str((fields or {}).get(key, "") or "").strip()]
    if missing:
        notes.append("В деле не заполнены разделы: " + ", ".join(missing)
                     + " — по образцу дело передаётся со всеми шестью "
                       "разделами.")
    if not str((fields or {}).get("defendants", "") or "").strip():
        notes.append("Строка «Обвиняемые» пуста: из дела не видно, в отношении "
                     "кого оно собрано.")
    links = list((fields or {}).get("materials_links") or [])
    if case is not None:
        memory = collect_links(getattr(case, "appeal_raw", ""),
                               getattr(case, "facts_video", ""),
                               getattr(case, "facts_against", ""),
                               getattr(case, "facts_for", ""),
                               getattr(case, "own_decision", ""))
        lost = [link for link in memory if link not in links]
        if lost:
            notes.append("Ссылки из материалов дела не попали в раздел "
                         "«VI. МАТЕРИАЛЫ ДЕЛА»: " + ", ".join(lost[:6]))
    if not links and not str((fields or {}).get("materials", "") or "").strip():
        notes.append("Раздел «VI. МАТЕРИАЛЫ ДЕЛА» пуст: без ссылок на "
                     "постановления и материалы дело нельзя проверить.")
    return notes


def make_dossier_number(prosecutor: str, when=None, seq: int = 1) -> str:
    """`DJA-<ДДММГГГГ><инициалы>-<NN>`: дата дела и инициалы прокурора.

    Образец: `DJA-16112026DG-01` — дело Don Gold от 16.11.2026, первый номер.
    Инициалы — первые буквы двух первых слов имени прокурора латиницей или
    кириллицей (кириллица транслитерируется по первым буквам как есть в
    верхнем регистре: «Jonathan Raine» → JR).
    """
    moment = when or datetime.now()
    words = [w for w in re.split(r"\s+", str(prosecutor or "").strip()) if w]
    letters = "".join(w[0] for w in words[:2]).upper() or "OGP"
    letters = re.sub(r"[^A-ZА-ЯЁ]", "", letters) or "OGP"
    return f"DJA-{moment.strftime('%d%m%Y')}{letters}-{int(seq):02d}"


def dossier_request(case, prosecutor: str) -> str:
    """Заявка на итоговое «Дело»: память дела + дословный образец блока (v72)."""
    stages = []
    for row in getattr(case, "stages", []) or []:
        if not isinstance(row, dict):
            continue
        stages.append(f"  этап {row.get('kind')}: документ "
                      f"№ {row.get('doc_number') or '—'}"
                      + (f", {row.get('when')}" if row.get("when") else ""))
    plan = []
    for step in getattr(case, "work_plan", []) or []:
        if isinstance(step, dict):
            plan.append(f"  {step.get('n')}. {step.get('title')}"
                        + (" [выполнен]" if step.get("done") else ""))
    links = collect_links(getattr(case, "appeal_raw", ""),
                          getattr(case, "facts_video", ""),
                          getattr(case, "facts_against", ""),
                          getattr(case, "facts_for", ""),
                          getattr(case, "own_decision", ""))
    number = make_dossier_number(prosecutor, seq=_next_seq(case))
    parts = [
        f"ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ № {case.number} "
        f"(делопроизводство {number}) — ДЕЛО",
        "",
        "Прокурор: " + str(prosecutor or ""),
        "Заявитель: " + str(case.get("applicant_name")
                            if hasattr(case, "get") else ""),
        "",
        "ТЕКСТ ОБРАЩЕНИЯ:",
        str(getattr(case, "appeal_raw", "") or "").strip(),
        "",
        "ЧТО СТАЛО ИЗВЕСТНО ПО ЭТАПАМ (память дела):",
        "Видеофиксация и материалы: "
        + str(getattr(case, "facts_video", "") or "").strip(),
        "Доводы против: " + str(getattr(case, "facts_against", "") or "").strip(),
        "Доводы за: " + str(getattr(case, "facts_for", "") or "").strip(),
        "Решение прокурора: "
        + str(getattr(case, "own_decision", "") or "").strip(),
        "",
        "ВЫНЕСЕННЫЕ ПОСТАНОВЛЕНИЯ:",
        "\n".join(stages) or "  (нет)",
        "ПОРЯДОК ЭТАПА 2:",
        "\n".join(plan) or "  (нет)",
        "",
        "ССЫЛКИ, КОТОРЫЕ НАДО ПОМЕСТИТЬ В РАЗДЕЛ «VI. МАТЕРИАЛЫ ДЕЛА» "
        "(каждую с новой строки, без нумерации):",
        "\n".join(links) or "  (ссылок в материалах нет)",
        "",
        "ЗАДАЧА: собери итоговое дело по обращению. Ответь ОДНИМ блоком "
        f"между маркерами {DOSSIER_START} и {DOSSIER_END} (маркеры — отдельными "
        "строками, тремя знаками «=»). Внутри блока — только метки и текст, "
        "без пояснений и без других блоков:",
        DOSSIER_START,
        f"Номер делопроизводства: {number}",
        "Дело направляется в: <орган или должностное лицо, куда передаётся "
        "дело>",
        "Дата дела: <ДД.ММ.ГГГГ>",
        "Обвиняемые: <имя и фамилия (ID-карта № …)>",
        "I. ОБЩИЕ СВЕДЕНИЯ: <орган, возбудивший делопроизводство; "
        "должностное лицо с номером удостоверения; дата и время возбуждения>",
        "II. ПРЕАМБУЛА: <от первого лица прокурора: где и при каких "
        "обстоятельствах выявлены признаки нарушения, что установлено "
        "непосредственно и по материалам>",
        "III. ХОД РАССЛЕДОВАНИЯ: <хронология строками «<дата, время> — "
        "<событие, постановление, результат>»; затем «Правовая оценка "
        "действий:» и «Позиция ОГП по наказанию:»>",
        "IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ: <нормы, которые применены и проверены, "
        "с указанием статей и частей; разграничение составов>",
        "V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ: <сведения об обвиняемом (имя, ID, "
        "телефон, место работы, должность), статьи УК; эпизоды строками "
        "«Первый эпизод — …», «Второй эпизод — …» с временем, местом и "
        "способом совершения>",
        "VI. МАТЕРИАЛЫ ДЕЛА: <каждая ссылка с новой строки с короткой "
        "подписью: «Постановление о возбуждении: https://…»>",
        "Разработал: <должность, имя прокурора; дата; подпись>",
        DOSSIER_END,
        "",
        "ТРЕБОВАНИЯ: 1) разделы и их порядок — ДОСЛОВНО как в образце выше; "
        "2) номер делопроизводства НЕ меняй; 3) в «VI. МАТЕРИАЛЫ ДЕЛА» помести "
        "ссылки из списка выше и те, что названы в постановлениях, — каждую "
        "отдельной строкой; 4) даты и номера постановлений бери из памяти "
        "дела, не выдумывай; 5) вне блока дела ничего не печатай.",
    ]
    return "\n".join(parts)


def _next_seq(case) -> int:
    """Порядковый номер дела в году: сколько дел уже собрано по делу-обращению."""
    return int(len((getattr(case, "dossier_history", None) or [])) + 1)


# --------------------------------------------------------------------------- #
#  PNG: наш бланк, содержимое — разделы дела
# --------------------------------------------------------------------------- #

def render_dossier_png(fields: dict, assets=None) -> list:
    """Страницы дела PNG (A4 200 dpi) в стиле бланка ОГП (v72)."""
    assets = assets or render.DocAssets()
    if hasattr(assets, "for_gov"):
        assets = assets.for_gov()
    pages: list = []
    page = render._new_page(assets)
    from PIL import ImageDraw
    draw = ImageDraw.Draw(page)
    center = render.PAGE_W // 2
    y = render.MARGIN_TOP
    logo_bottom = render._paste_logo(page, assets.coat, 260, center, y)
    y = (logo_bottom + 18) if logo_bottom > y else y + 8
    f_dept = assets.fonts.get(32, "bold")
    for line in ("STATE OF SAN-ANDREAS", "OFFICE OF THE ATTORNEY GENERAL"):
        draw.text((center, y), line, font=f_dept, fill=render.ACCENT,
                  anchor="ma")
        y += 42
    f_num = assets.fonts.get(30, "bold")
    draw.text((center, y), f"ДЕЛО № {fields.get('number', '')}",
              font=f_num, fill=render.INK, anchor="ma")
    y += 44
    city = ", ".join(x for x in ("г. Лос-Сантос", fields.get("date", "")) if x)
    if city:
        draw.text((center, y), city, font=assets.fonts.get(24, "body"),
                  fill=render.MUTED, anchor="ma")
        y += 34
    y += 6
    draw.line((render.MARGIN_X, y, render.PAGE_W - render.MARGIN_X, y),
              fill=render.LINE, width=2)
    y += 40
    f_title = assets.fonts.get(40, "bold")
    title = "О ПРОВЕРКЕ ОБРАЩЕНИЯ И ПЕРЕДАЧЕ МАТЕРИАЛОВ В УГОЛОВНОЕ ПРОИЗВОДСТВО"
    for line in render._wrap(draw, title, f_title,
                             render.PAGE_W - 2 * render.MARGIN_X):
        draw.text((center, y), line, font=f_title, fill=render.INK, anchor="ma")
        y += 52
    y += 28

    max_width = render.PAGE_W - 2 * render.MARGIN_X
    limit = render.PAGE_H - render.MARGIN_BOTTOM - 120
    f_body = assets.fonts.get(28, "body")
    f_head = assets.fonts.get(30, "bold")
    line_h = 44

    def ensure(height: int) -> None:
        nonlocal page, draw, y
        if y + height <= limit:
            return
        pages.append(page)
        page = render._new_page(assets)
        draw = ImageDraw.Draw(page)
        y = render.MARGIN_TOP
        draw.text((center, y), f"ДЕЛО № {fields.get('number', '')}",
                  font=assets.fonts.get(24, "bold"), fill=render.MUTED,
                  anchor="ma")
        draw.line((render.MARGIN_X, y + 42, render.PAGE_W - render.MARGIN_X,
                   y + 42), fill=render.LINE, width=1)
        y += 66

    def paragraph(text: str, gap: int = 20) -> None:
        nonlocal y
        text = str(text or "").strip()
        if not text:
            return
        for piece in text.split("\n"):
            piece = piece.strip()
            if not piece:
                continue
            # `draw_justified` сам режет строки и тянет их до правого поля —
            # тот же приём, что в бланке постановления (`para` в
            # `render_document`), поэтому дело выглядит как наши документы.
            height = len(render._wrap(draw, piece, f_body, max_width)) * line_h
            ensure(height)
            y = render.draw_justified(draw, piece, f_body, render.MARGIN_X, y,
                                      max_width, line_h)
        y += gap

    def heading(text: str) -> None:
        nonlocal y
        ensure(60)
        draw.text((render.MARGIN_X, y), text, font=f_head, fill=render.ACCENT,
                  anchor="la")
        y += 52

    for label, key in (("Дело направляется в", "directed"),
                       ("Обвиняемые", "defendants")):
        value = str(fields.get(key, "") or "").strip()
        if value:
            paragraph(f"{label}: {value}", gap=10)
    for key in ("general", "preamble", "course", "legal", "indictment"):
        if str(fields.get(key, "") or "").strip():
            heading(SECTION_TITLES[key])
            paragraph(fields.get(key, ""))
    materials = str(fields.get("materials", "") or "").strip()
    if materials:
        heading(SECTION_TITLES["materials"])
        paragraph(materials)
    author = str(fields.get("author", "") or "").strip()
    if author:
        ensure(120)
        y += 10
        paragraph(author, gap=0)

    pages.append(page)
    total = len(pages)
    for index, sheet in enumerate(pages, 1):
        sheet_draw = ImageDraw.Draw(sheet)
        sheet_draw.text(
            (render.PAGE_W - render.MARGIN_X, render.PAGE_H - 84),
            f"стр. {index} из {total}", font=assets.fonts.get(22, "body"),
            fill=render.MUTED, anchor="ra")
        sheet_draw.text(
            (render.MARGIN_X, render.PAGE_H - 84),
            f"Дело № {fields.get('number', '')}",
            font=assets.fonts.get(22, "body"), fill=render.MUTED, anchor="la")
    return pages


def save_dossier_pages(pages: list, folder: Path, stem: str) -> list:
    """PNG дела в папку: `Дело — стр. 1.png`, `Дело — стр. 2.png`…"""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, page in enumerate(pages, 1):
        path = folder / f"{stem} — стр. {index}.png"
        page.save(path, format="PNG")
        paths.append(path)
    return paths


# --------------------------------------------------------------------------- #
#  HTML: читаемая страница дела со кликабельными ссылками
# --------------------------------------------------------------------------- #

def dossier_html(fields: dict, case_number: str = "") -> str:
    """Страница дела: разделы образца + ссылки раздела VI как `<a href>`."""
    esc = html.escape
    parts = [
        "<!DOCTYPE html>",
        '<html lang="ru">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Дело № {esc(str(fields.get('number', '')))}"
        + (f" — обращение № {esc(str(case_number))}" if case_number else "")
        + "</title>",
        "<style>",
        "body { font-family: Georgia, 'Times New Roman', serif; "
        "max-width: 46em; margin: 2.5em auto; padding: 0 1.2em; "
        "color: #181a20; line-height: 1.55; }",
        "header { border-bottom: 3px double #12265c; padding-bottom: 1em; "
        "margin-bottom: 1.6em; text-align: center; }",
        "header .dept { color: #12265c; font-weight: 700; "
        "letter-spacing: .08em; }",
        "h1 { font-size: 1.5em; margin: .6em 0 .2em; }",
        "h2 { color: #12265c; margin-top: 1.6em; border-bottom: 1px solid "
        "#aab0bc; padding-bottom: .2em; }",
        ".meta { color: #5a606c; }",
        "p { text-align: justify; margin: .5em 0; }",
        "ul.materials { list-style: none; padding-left: 0; }",
        "ul.materials li { margin: .45em 0; padding-left: 1.1em; "
        "text-indent: -1.1em; }",
        "a { color: #0b4ea2; word-break: break-all; }",
        "footer { margin-top: 2.4em; border-top: 1px solid #aab0bc; "
        "padding-top: .8em; color: #5a606c; font-size: .92em; }",
        "</style>",
        "</head>",
        "<body>",
        "<header>",
        '<div class="dept">STATE OF SAN-ANDREAS<br>'
        "OFFICE OF THE ATTORNEY GENERAL</div>",
        f"<h1>ДЕЛО № {esc(str(fields.get('number', '')))}</h1>",
        f'<div class="meta">{esc(str(fields.get("date", "")))}'
        + (f" · обращение № {esc(str(case_number))}" if case_number else "")
        + "</div>",
        "</header>",
    ]
    for label, key in (("Дело направляется в", "directed"),
                       ("Обвиняемые", "defendants")):
        value = str(fields.get(key, "") or "").strip()
        if value:
            parts.append(f"<p><strong>{label}:</strong> {esc(value)}</p>")
    for key in ("general", "preamble", "course", "legal", "indictment"):
        text = str(fields.get(key, "") or "").strip()
        if not text:
            continue
        parts.append(f"<h2>{SECTION_TITLES[key]}</h2>")
        for piece in text.split("\n"):
            piece = piece.strip()
            if piece:
                parts.append(f"<p>{_html_with_links(piece)}</p>")
    materials = str(fields.get("materials", "") or "").strip()
    if materials:
        parts.append(f"<h2>{SECTION_TITLES['materials']}</h2>")
        parts.append('<ul class="materials">')
        for piece in materials.split("\n"):
            piece = piece.strip()
            if piece:
                parts.append(f"<li>{_html_with_links(piece)}</li>")
        parts.append("</ul>")
    author = str(fields.get("author", "") or "").strip()
    if author:
        parts.append("<footer>" + "<br>".join(
            esc(x) for x in author.split("\n") if x.strip()) + "</footer>")
    parts += ["</body>", "</html>"]
    return "\n".join(parts)


def _html_with_links(line: str) -> str:
    """Текст строки с экранированием, а ссылки — кликабельными `<a href>`."""
    out: list = []
    cursor = 0
    for match in _LINK_RE.finditer(line):
        out.append(html.escape(line[cursor:match.start()]))
        link = match.group(0).rstrip(".,;:")
        out.append(f'<a href="{html.escape(link, quote=True)}" '
                   f'target="_blank" rel="noopener">'
                   f"{html.escape(link)}</a>")
        cursor = match.end()
    out.append(html.escape(line[cursor:]))
    return "".join(out)
