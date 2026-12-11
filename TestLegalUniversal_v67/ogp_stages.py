"""ogp_stages.py — три этапа обращения и цепочки-варианты этапа 2 (v62).

Замечание пользователя (v62): «Цепочка этапов» должна полностью заменить
старую вкладку «Постановление»; этапов три, кнопка одна и она называет
текущий узел («Этап 1» → «Этап 2.1» → «Этап 2.2» → «Этап 3»), а .png
печатает отдельная кнопка «Сформировать» у каждого этапа/подэтапа.

Согласованное ТЗ (ответы пользователя на вопросы перед разработкой):

1. **Этап 1** — ровно три состояния: принятие / отказ / переадресация.
   Отказ и переадресация для нас равны: обращение ушло, дело закрыто,
   этапы 2 и 3 не наступают.
2. **Этап 2** наступает только при принятии. ИИ присылает **минимум три
   цепочки** (варианта порядка постановлений), у каждой свой прогресс; активна
   одна, переключаться можно в любой момент, прогресс других не стирается.
   Внутри цепочки подэтапы 2.1, 2.2, … идут строго по порядку.
3. **Этап 3** — без подэтапов: ИИ по смыслу обращения, ответа этапа 1 и всех
   пройденных подэтапов САМ выбирает вид завершения (суд, завершение
   производства, санкция, прекращение). Прокурор может поправить и
   пересобрать.
4. У каждого узла два поля: **поле 1** — что ввёл прокурор (правится), **поле
   2** — ответ ИИ (только чтение). Если поле 1 изменилось после ответа, поле 2
   помечается «устарело» и дальше по цепочке идти нельзя.
5. У каждого узла своя кнопка «Сформировать» и индикатор «PNG сформирован».

Модуль не зависит от Qt: раскладку, подписи кнопок и состояние цепочки
проверяют обычные тесты.
"""

from __future__ import annotations

import re

#: v64: разбор служебных блоков ответа ИИ (проверка обращения, цепочки,
#: рекомендации) живёт в модуле данных прокуратуры; цикла нет — он
#: `ogp_stages` не импортирует.
import postanovlenie_prokuror_data as gdata
import ogp_chain

# --------------------------------------------------------------------------- #
#  Этапы
# --------------------------------------------------------------------------- #

ETAP_1 = 1
ETAP_2 = 2
ETAP_3 = 3

#: Сколько вариантов цепочки ИИ присылает на этапе 1.
#: v66 (решение пользователя): не «минимум три», а объективный минимум — один
#: вариант тоже ответ. Верхняя граница поднята с 5 до 8, чтобы «3-4 и далее»
#: не обрезалось, а буквы A…H покрывали любой разумный ответ.
MIN_CHAINS = 1
MAX_CHAINS = 8
MAX_STEPS = 12

#: Состояния этапа 1 (v62: три, а не пять).
STATE_ACCEPT = ogp_chain.OUTCOME_ACCEPT       # «accept»
STATE_REFUSE = ogp_chain.OUTCOME_REFUSE       # «refuse»
STATE_REDIRECT = ogp_chain.OUTCOME_REDIRECT   # «redirect»

#: Порядок кнопок этапа 1 в форме.
STAGE1_STATES: tuple = (STATE_ACCEPT, STATE_REFUSE, STATE_REDIRECT)

STAGE1_LABELS: dict = {
    STATE_ACCEPT: "принятие",
    STATE_REFUSE: "отказ",
    STATE_REDIRECT: "переадресация",
}

#: Короткое пояснение к каждому состоянию этапа 1.
STAGE1_HINTS: dict = {
    STATE_ACCEPT: "обращение по форме и нашего ведомства — открывается этап 2",
    STATE_REFUSE: "основание статьи 16 Регламента с номером пункта — дело закрыто",
    STATE_REDIRECT: "вопрос чужого органа — обращение ушло, дело закрыто",
}

#: Состояния, которые закрывают дело для нас.
CLOSING_STATES: tuple = (STATE_REFUSE, STATE_REDIRECT)


def stage1_label(state: str) -> str:
    "Подпись состояния этапа 1."
    return STAGE1_LABELS.get(state, "решение")


def stage1_closes(state: str) -> bool:
    "Закрывает ли это состояние дело для нас (этапы 2 и 3 не наступают)."
    return str(state or "") in CLOSING_STATES


def stage1_from_outcome(outcome: str) -> str:
    """Старый пятиисходный ответ ИИ (v60–v61) → три состояния v62.

    «Недостатки» и «прекращение» из прежней блок-схемы для нас означают, что
    обращение не пошло в работу: недостатки — заявитель не устранил форму,
    прекращение — обращение отозвано. Оба сводятся к отказу, чтобы старые
    дела открывались в новой форме без потери решения.
    """
    outcome = str(outcome or "")
    if outcome == ogp_chain.OUTCOME_ACCEPT:
        return STATE_ACCEPT
    if outcome == ogp_chain.OUTCOME_REDIRECT:
        return STATE_REDIRECT
    if outcome in (ogp_chain.OUTCOME_REFUSE, ogp_chain.OUTCOME_DEFECTS,
                   ogp_chain.OUTCOME_STOP):
        return STATE_REFUSE
    return ""


# --------------------------------------------------------------------------- #
#  Цепочки этапа 2
# --------------------------------------------------------------------------- #

CHAIN_START = "===ЦЕПОЧКИ ЭТАПА 2==="
CHAIN_END = "===КОНЕЦ ЦЕПОЧЕК==="
#: v63: те же маркеры без «===» и в любом регистре. ИИ часто отвечает
#: «ЦЕПОЧКИ ЭТАПА 2» отдельной строкой, а клиент искал строку с «===».
#: v67 (выгрузка «Постановлени_67.7z», сеанс 20261128-224545-10052-7831a5):
#: ИИ ответил «ЦЕПОЧКА ЭТАПА 2» (единственное число, без «===») и
#: «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» — блок не разобрался, `work_chains=[]`, этап 2 не
#: открылся. Поэтому маркер ищем ПО СТРОКЕ ЦЕЛИКОМ и в обоих числах, плюс
#: заголовок «ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2». Привязка к строке обязательна:
#: прежний поиск находил «ЦЕПОЧКИ ЭТАПА 2» ВНУТРИ строки «КОНЕЦ ЦЕПОЧКИ
#: ЭТАПА 2», `chains_present()` сообщал «блок есть», а телом блока становился
#: текст ПОСЛЕ него — рекомендации (в журнале `gov.intake.incomplete chains=0`).
_CHAIN_START_SOFT = re.compile(
    r"^[=*_\s]*(?:ВАРИАНТЫ?\s+)?ЦЕПОЧК[ИИА]\s+ЭТАПА\s*2[=*_\s]*$",
    re.I | re.M)
_CHAIN_END_SOFT = re.compile(
    r"^[=*_\s]*КОНЕЦ\s+(?:ЦЕПОЧЕК|ЦЕПОЧК[ИА](?:\s+ЭТАПА\s*2)?|ВАРИАНТОВ)"
    r"[=*_\s]*$", re.I | re.M)

#: Мягкий маркер конца блока проверки обращения (v67): «КОНЕЦ ПРОВЕРКИ»
#: отдельной строкой, с «===» или без.
_INTAKE_END_LINE = re.compile(r"^[=*_\s]*КОНЕЦ\s+ПРОВЕРКИ[=*_\s]*$",
                              re.I | re.M)

#: Заголовок блока рекомендаций отдельной строкой (v67): «РЕКОМЕНДАЦИИ»,
#: «===РЕКОМЕНДАЦИИ===», «РЕКОМЕНДАЦИИ ПРОКУРОРУ». Граница нужна, когда ИИ не
#: поставил маркер конца цепочек: иначе пункты рекомендаций становились шагами.
_RECO_HEAD_LINE = re.compile(
    r"^[=*_\s]*РЕКОМЕНДАЦИИ(?:\s+ПРОКУРОРУ)?[=*_\s:]*$", re.I | re.M)

#: Сколько шагов нужно, чтобы собрать цепочку без маркеров вариантов (v67).
MIN_LOOSE_STEPS = 2


def _plain_markers(text: str) -> str:
    """Убирает markdown-обёртки вокруг маркеров цепочек (v63).

    ИИ иногда отвечает «**ЦЕПОЧКА A: …**» или «### ЦЕПОЧКИ ЭТАПА 2» — тогда
    `_CHAIN_LINE` не срабатывал, и цепочек в форме не появлялось.
    """
    lines = []
    for line in str(text or "").splitlines():
        stripped = line.strip()
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = stripped.replace("**", "").replace("__", "").strip()
        lines.append(stripped)
    return "\n".join(lines)
#: Маркер одной цепочки внутри блока: «===ЦЕПОЧКА A: название===».
#: v67: ИИ пишет и «ВАРИАНТ A — Полная проверка с истребованием материалов…»
#: (выгрузка «Постановлени_67.7z»), поэтому принимаем оба слова, разделители
#: «:», «.», «-», «—», «–» и кавычки вокруг буквы. Буква не должна сливаться
#: со словом: «ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2» — заголовок блока, а не вариант
#: (иначе появлялся бы фантомный вариант «Ы»).
_CHAIN_LINE = re.compile(
    r"^\s*=*\s*(?:ЦЕПОЧКА|ВАРИАНТ|ПУТЬ)(?![А-ЯЁа-яё])\s*[«\"\']?\s*"
    r"([A-ZА-ЯЁ0-9]{1,2})\s*[»\"\']?\s*(?:[:.\-—–]\s*(.*?))?\s*=*\s*$",
    re.I)
#: Строка шага: «1. О вызове …», «Шаг 2 — …», а также (v63) шаг БЕЗ номера —
#: «Об истребовании информации — запросить …». Выгрузка `Постановление.7z`:
#: ИИ прислал три цепочки без маркеров и без номеров шагов, и клиент не видел
#: ни одной цепочки, хотя блок с ними был в ответе.
_STEP_LINE = re.compile(r"^\s*(?:шаг\s*)?(\d{1,2})\s*(?:[.)]|[-—–])\s*(.+)$", re.I)
_STEP_NO_NUMBER = re.compile(
    r"^\s*(?:О|Об)\s+[А-ЯЁA-Zа-яёa-z][^—–]{4,90}\s[—–-]\s*(.+)$")
_TITLE_LINE = re.compile(r"^\s*(?:НАЗВАНИЕ|ПОДХОД|СУТЬ)\s*:\s*(.+)$", re.I)
_WHY_LINE = re.compile(r"^\s*(?:ЗАЧЕМ|ПОЧЕМУ|ВЫГОДА)\s*:\s*(.+)$", re.I)


def chain_letters(count: int = MIN_CHAINS) -> list:
    """Буквы вариантов цепочки: A, B, C …"""
    base = "ABCDEFGH"
    return list(base[:max(1, min(int(count or MIN_CHAINS), MAX_CHAINS))])


def _chains_body(body: str) -> str:
    """Граница тела блока цепочек: маркер конца или начало рекомендаций (v67).

    ИИ не всегда печатает «===КОНЕЦ ЦЕПОЧЕК===» (в выгрузке
    «Постановлени_67.7z» было «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2»), а без границы в блок
    попадали пункты рекомендаций: «Обратить особое внимание на статус …»
    распознавалось как шаг последней цепочки.
    """
    text = str(body or "")
    cut = len(text)
    for regex in (_CHAIN_END_SOFT, _RECO_HEAD_LINE):
        found = regex.search(text)
        if found is not None:
            cut = min(cut, found.start())
    return text[:cut]


def _step_from_line(stripped: str, next_n: int) -> dict | None:
    """Шаг цепочки из одной строки (v63: с номером и без номера).

    «1. О вызове на допрос — …», «Шаг 2 — …», «Об истребовании информации — …».
    `next_n` — номер по порядку для строки без номера (`_renumber` всё равно
    перенумерует шаги внутри цепочки).
    """
    step = _STEP_LINE.match(stripped)
    if step:
        title, why = _split_step_body(step.group(2))
        return {
            "n": int(step.group(1)),
            "kind": ogp_chain.step_kind_from_text(title) or
                    ogp_chain.step_kind_from_text(why),
            "title": title,
            "why": why,
        }
    if _STEP_NO_NUMBER.match(stripped):
        # Название оставляем как у ИИ («Об истребовании видеофиксации»):
        # именно оно печатается в подписи подэтапа и в имени PNG.
        title, why = _split_step_body(stripped)
        if len(title) >= 6:
            return {
                "n": next_n,
                "kind": ogp_chain.step_kind_from_text(title) or
                        ogp_chain.step_kind_from_text(why),
                "title": title,
                "why": why,
            }
    return None


def _loose_chains(raw: str) -> list:
    """Один вариант «A» из строк шагов, когда маркеров вариантов нет (v67).

    Решение пользователя по выгрузке «Постановлени_67.7z» (`single_chain`):
    этап 2 не должен блокироваться навсегда, если ИИ прислал шаги без
    заголовков вариантов. Смотрим только ту часть ответа, которая идёт ПОСЛЕ
    блока проверки обращения и ДО блока рекомендаций: в самой проверке тоже
    бывают списки («Что проверить:»), а рекомендации — не шаги.
    """
    body = str(raw or "")
    start = _INTAKE_END_LINE.search(body)
    if start is not None:
        body = body[start.end():]
    end = _RECO_HEAD_LINE.search(body)
    if end is not None:
        body = body[:end.start()]
    steps: list = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        step = _step_from_line(stripped, len(steps) + 1)
        if step is not None:
            steps.append(step)
    if len(steps) < MIN_LOOSE_STEPS:
        return []
    return _renumber([{
        "letter": "A",
        "title": "порядок от ИИ",
        "why": "",
        "steps": steps,
    }])


def split_chains(text: str) -> list:
    """Разбирает блок «===ЦЕПОЧКИ ЭТАПА 2===» на варианты.

    Возвращает список ``{letter, title, why, steps:[{n, kind, title, why}]}``.
    Если блока нет, но есть старый одиночный план (``===ПЛАН ЭТАПА 2===``),
    он превращается в единственный вариант «A» — старые ответы ИИ и старые
    дела продолжают работать.
    """
    raw = str(text or "")
    # v63: ИИ не всегда ставит «===» вокруг маркеров и не всегда нумерует
    # шаги. Убираем разметку и разбираем блок по «мягкому» заголовку.
    raw = _plain_markers(raw)
    start_rx = _CHAIN_START_SOFT.search(raw)
    chains: list = []
    if start_rx is not None:
        body = _chains_body(raw[start_rx.end():])
        current = None
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            marker = _CHAIN_LINE.match(stripped)
            if marker:
                current = {
                    "letter": marker.group(1).upper()[:1],
                    "title": (marker.group(2) or "").strip(" .:—-"),
                    "why": "",
                    "steps": [],
                }
                chains.append(current)
                continue
            if current is None:
                continue
            title_line = _TITLE_LINE.match(stripped)
            if title_line:
                current["title"] = title_line.group(1).strip(" .")
                continue
            why_line = _WHY_LINE.match(stripped)
            if why_line:
                current["why"] = why_line.group(1).strip(" .")
                continue
            step = _step_from_line(stripped, len(current["steps"]) + 1)
            if step is not None:
                current["steps"].append(step)
    for chain in chains:
        chain["steps"].sort(key=lambda item: item["n"])
    chains = [chain for chain in chains if chain["steps"]]
    if chains:
        return _renumber(chains)
    single = ogp_chain.parse_plan(raw)
    if single:
        return [{
            "letter": "A",
            "title": "порядок от ИИ",
            "why": "",
            "steps": [{"n": step.get("n"), "kind": step.get("kind", ""),
                       "title": step.get("title", ""),
                       "why": step.get("why", "")} for step in single],
        }]
    # v67 (`single_chain`): маркеров нет вовсе, но шаги в ответе есть.
    return _loose_chains(raw)


def _split_step_body(body: str) -> tuple:
    body = str(body or "").strip()
    for sep in (" — ", " – ", " - ", ": ", ";"):
        if sep in body:
            title, why = body.split(sep, 1)
            return title.strip(" .»«\"'"), why.strip(" .")
    return body.strip(" .»«\"'"), ""


def _renumber(chains: list) -> list:
    "Подэтапы нумеруются подряд 1..N внутри каждой цепочки."
    for chain in chains:
        chain["steps"] = [
            dict(step, n=index)
            for index, step in enumerate(chain["steps"], start=1)
        ][:MAX_STEPS]
    return chains[:MAX_CHAINS]


def chains_present(text: str) -> bool:
    """Есть ли в ответе блок вариантов цепочки (v62, v63 — без «===», v67 — по строке).

    v67: маркер ищется ПО СТРОКЕ ЦЕЛИКОМ. Прежний поиск находил «ЦЕПОЧКИ
    ЭТАПА 2» внутри строки «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» и сообщал, что блок
    цепочек есть, когда разбор давал ноль вариантов.
    """
    raw = _plain_markers(str(text or ""))
    if CHAIN_START in raw or _CHAIN_START_SOFT.search(raw):
        return True
    if ogp_chain.plan_present(raw):
        return True
    return any(_CHAIN_LINE.match(line.strip()) for line in raw.splitlines())


#: Маркеры блока рекомендаций прокурору (промт 1.34, п.8.1.3). Блок служебный:
#: в постановление он не идёт, а показывается прокурору подсказкой в «Цепочке
#: этапов» (решение пользователя по выгрузке `этап-1 — принятие.7z`).
_RECO_START_SOFT = re.compile(r"=*\s*РЕКОМЕНДАЦИИ\s*=*", re.I)
_RECO_END_SOFT = re.compile(r"=*\s*КОНЕЦ\s+РЕКОМЕНДАЦИЙ\s*=*", re.I)


def split_recommendations(text: str) -> list:
    """Пункты блока «РЕКОМЕНДАЦИИ» из ответа этапа 1 (v64).

    Возвращает список строк ``{n, text}`` — что сделать прокурору до первого
    постановления этапа 2, на что посмотреть в доказательствах и чем дело
    скорее всего закончится. Пустой список, если блока нет.
    """
    raw = _plain_markers(str(text or ""))
    start = _RECO_START_SOFT.search(raw)
    if start is None:
        return []
    body = raw[start.end():]
    end = _RECO_END_SOFT.search(body)
    if end is not None:
        body = body[:end.start()]
    rows: list = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        step = _STEP_LINE.match(stripped)
        if step:
            rows.append({"n": len(rows) + 1, "text": step.group(2).strip(" .")})
            continue
        bullet = re.match(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*(.+)$", stripped)
        rows.append({"n": len(rows) + 1,
                     "text": (bullet.group(1) if bullet else stripped).strip(" .")})
    return rows[:MAX_STEPS]


def answer_for_context(case, kind) -> str:
    """Ответ узла, который можно показать ИИ как память дела (v64).

    В узле «1» лежит служебный ответ этапа 1: блок проверки, варианты цепочки
    и рекомендации. Цепочки заявка печатает отдельно (`chain_progress`), а
    рекомендации — подсказка прокурору, ИИ они не нужны. Поэтому от этапа 1 в
    контекст идёт только блок «ПРОВЕРКА ОБРАЩЕНИЯ … КОНЕЦ ПРОВЕРКИ».
    """
    answer = str(case.work_node(kind).get("answer", "") or "").strip()
    if not answer:
        return ""
    if str(kind) == "1":
        start = gdata._INTAKE_BLOCK_START.search(answer)
        if start is not None:
            body = answer[start.start():]
            end = gdata._INTAKE_BLOCK_END.search(body)
            if end is not None:
                body = body[:end.end()]
            return body.strip()
    return gdata.strip_service_blocks(answer).strip()


# --------------------------------------------------------------------------- #
#  Подписи узлов и кнопок
# --------------------------------------------------------------------------- #

def step_label(letter: str, number: int) -> str:
    """Метка подэтапа этапа 2: «2.1».

    Буква варианта цепочки в подпись кнопки не входит: пользователь просил
    ровно «Этап 2.1», «Этап 2.2», а вариант виден в «Цепочке этапов».
    """
    return f"2.{int(number)}"


def node_caption(case) -> str:
    """Подпись главной кнопки: «Этап 1» / «Этап 2.1» / «Этап 3».

    Кнопка одна и называется по активному узлу цепочки — так просил
    пользователь: «кнопка Этап 1, Этап 2.1, 2.2 …, Этап 3 — это по сути одна
    и та же, меняется её название и привязка к этапу».
    """
    if not str(getattr(case, "appeal_raw", "") or "").strip():
        return "Этап 1"
    state = str(getattr(case, "outcome", "") or "")
    if not state:
        return "Этап 1"
    if stage1_closes(state):
        return "Этап 1"
    if not _plan(case):
        # v66: обращение принято, а вариантов цепочки нет. Раньше кнопка
        # называлась «Этап 2» и была выключена, а подсказка говорила про этап 3
        # (`_active_node_kind` возвращал «3»). Повторный запрос цепочек — это
        # заявка этапа 1, поэтому и подпись остаётся «Этап 1».
        return "Этап 1"
    number = int(case.next_work_step() or 0)
    if number:
        return "Этап " + step_label(str(getattr(case, "work_letter", "") or ""), number)
    # Все подэтапы цепочки пройдены — итог.
    return "Этап 3"


def save_caption(stage) -> str:
    """Подпись кнопки «Сформировать»: «Сформировать постановление для Этапа 2.1»."""
    kind = str(stage or "")
    if kind == "1":
        return "Сформировать постановление для Этапа 1"
    if kind == "3":
        return "Сформировать постановление для Этапа 3"
    return f"Сформировать постановление для Этапа {kind}"


def save_ready(stage) -> bool:
    """Можно ли печатать постановление по этому узлу (нужен ответ ИИ)."""
    return bool(str(stage or "").strip(" ."))


# --------------------------------------------------------------------------- #
#  Узел цепочки: индексы вида «1», «2.1», «3»
# --------------------------------------------------------------------------- #

def parse_node(kind) -> dict:
    """«2.3» → {etap: 2, letter: '', step: 3}; «3» → {etap: 3, step: 0}."""
    text = str(kind or "").strip().strip("эт. ").replace(",", ".")
    match = re.match(r"^([123])(?:\.(\d{1,2}))?$", text)
    if not match:
        return {"etap": 0, "letter": "", "step": 0}
    etap = int(match.group(1))
    step = int(match.group(2) or 0)
    if etap != ETAP_2:
        step = 0
    return {"etap": etap, "letter": "", "step": step}


def node_folder(base: str, kind) -> str:
    """Имя подпапки узла: «эт.1», «эт.2.3», «эт.3» (v62).

    ``base`` — папка обращения; к ней добавляется подпапка узла и, если у
    прокурора несколько вариантов цепочки, буква варианта («эт.A-2.1»).
    """
    parsed = parse_node(kind)
    if not parsed["etap"]:
        return str(base)
    if parsed["etap"] == ETAP_2 and parsed["step"]:
        name = f"эт.{parsed['step'] and '2.' + str(parsed['step'])}"
    elif parsed["etap"] == ETAP_1:
        name = "эт.1"
    else:
        name = "эт.3"
    suffix = f" ({base})" if base else ""
    return name + suffix


# --------------------------------------------------------------------------- #
#  Состояние узлов для интерфейса
# --------------------------------------------------------------------------- #

def _plan(case) -> list:
    """Шаги активного варианта цепочки (v63).

    `case.work_plan` — копия шагов активного варианта, и она легко отстаёт:
    после `apply_chains()` буква уже новая, а копия — от прошлого варианта.
    Поэтому ядро всегда спрашивает `case.current_plan()` (он находит вариант
    по букве и подстраховывается копией). `hasattr` нужен для старых тестовых
    заглушек, у которых есть только `work_plan`.
    """
    getter = getattr(case, "current_plan", None)
    if callable(getter):
        return list(getter() or [])
    return list(getattr(case, "work_plan", None) or [])


def node_state(case, kind) -> dict:
    """Что известно про узел: ответ ИИ, поле прокурора, PNG, устаревание.

    Возвращает ``{etap, step, answer, input, stale, png, done, caption,
    save_caption, can_run, can_save, hint}``. Интерфейс только рисует это.
    """
    parsed = parse_node(kind)
    etap, step = parsed["etap"], parsed["step"]
    node = case.work_node(kind) if etap else {}
    answer = str(node.get("answer", "") or "")
    user_input = str(node.get("input", "") or "")
    stale = bool(node.get("stale"))
    stage1 = stage1_from_outcome(getattr(case, "outcome", ""))
    state = {
        "kind": _norm_kind(etap, step),
        "etap": etap,
        "step": step,
        "answer": answer,
        "input": user_input,
        "stale": stale,
        "png": str(node.get("png", "") or ""),
        "done": bool(node.get("done")),
        "caption": node_caption(case) if etap else "",
        "save_caption": save_caption(_norm_kind(etap, step)) if etap else "",
        "can_run": False,
        "can_save": False,
        "hint": "",
    }
    if not etap:
        state["hint"] = "Неизвестный этап."
        return state
    if etap == ETAP_1:
        # v63: кнопка «Этап 1» доступна сразу после вставки текста обращения.
        # Раньше `can_run` считался по делу, а дело заполнялось только по
        # сигналу поля — при быстрой вставке кнопка оставалась выключенной
        # (п.1 выгрузки `Постановление.7z`). Повторная проверка разрешена
        # всегда, когда текст обращения есть.
        state["can_run"] = bool(str(case.appeal_raw or "").strip())
        state["can_save"] = bool(answer and stage1)
        state["hint"] = ("Вставьте текст обращения и нажмите «Этап 1»: ИИ решит "
                         "судьбу обращения и предложит цепочки этапа 2.")
        return state
    if not stage1:
        state["hint"] = "Сначала выполните этап 1."
        return state
    if stage1_closes(stage1):
        state["hint"] = (f"Этап 1 завершён: {stage1_label(stage1)} — этапы 2 и "
                         "3 не наступают.")
        return state
    if etap == ETAP_2:
        if not _plan(case):
            # v66: причину блокировки не прячем и предлагаем ручной повтор.
            state["hint"] = (
                "Обращение принято, но варианты цепочки этапа 2 от ИИ не "
                "получены — этап 2 не открывается. Запросите их повторно: "
                "кнопка «Этап 1» (или «Проверить ещё раз»). Локально цепочки "
                "не выдумываются.")
            return state
        step_info = _step_by_number(case, step)
        if not step_info:
            state["hint"] = f"Подэтап 2.{step} не найден в выбранной цепочке."
            return state
        blocked = _blocked_reason(case, step)
        state["can_run"] = not blocked
        state["can_save"] = bool(answer) and not step_info.get("needs_rerun", False)
        state["hint"] = blocked or (
            f"Подэтап 2.{step}: введите, что стало известно, и нажмите "
            f"«Этап 2.{step}».")
        return state
    # Этап 3
    state["can_run"] = _stage3_allowed(case)
    state["can_save"] = bool(answer)
    state["hint"] = ("ИИ сам выберет вид завершения по смыслу всех этапов — "
                     "нажмите «Этап 3», чтобы получить решение.")
    return state


def _norm_kind(etap: int, step: int) -> str:
    if not etap:
        return ""
    if etap == ETAP_2 and step:
        return f"2.{step}"
    return str(etap)


def _step_by_number(case, number: int) -> dict:
    for step in _plan(case):
        if int(step.get("n") or 0) == int(number or 0):
            return step
    return {}


def _previous_numbers(case, number: int) -> list:
    return [int(step.get("n") or 0) for step in _plan(case)
            if int(step.get("n") or 0) < int(number or 0)]


def _blocked_reason(case, number: int) -> str:
    """Почему нельзя отправить подэтап в ИИ (пусто — можно)."""
    for prev in _previous_numbers(case, number):
        node = case.work_node(f"2.{prev}")
        if not str(node.get("answer", "") or "").strip():
            return (f"Сначала пройдите подэтап 2.{prev}: подэтапы идут строго "
                    "по порядку.")
        if node.get("stale"):
            return (f"Поле 1 подэтапа 2.{prev} изменено после ответа ИИ — "
                    f"прогоните подэтап 2.{prev} снова.")
        if not node.get("done"):
            return f"Подэтап 2.{prev} ещё не отмечен выполненным."
    return ""


def _stage3_allowed(case) -> bool:
    """Этап 3 доступен, когда пройдены все подэтапы активной цепочки."""
    if not _plan(case):
        return False
    if not case.work_done():
        return False
    return not any(case.work_node(f"2.{int(step.get('n') or 0)}").get("stale")
                   for step in _plan(case))


def close_reason(case) -> str:
    """Что мешает закрыть обращение (v63, решение пользователя).

    Пользователь: «нажать можно в любой момент, но при незакрытых шагах —
    вопрос „шаги 2.2, 2.3 не вынесены, закрыть всё равно?“». Возвращает текст
    для этого вопроса; пустая строка — закрывать можно без предупреждений.
    """
    stage1 = stage1_from_outcome(getattr(case, "outcome", ""))
    if not stage1:
        return "этап 1 не выполнен"
    if stage1_closes(stage1):
        return "этап 1 — " + stage1_label(stage1).lower()
    plan = _plan(case)
    if not plan:
        return "план этапа 2 не получен"
    pending = [int(step.get("n") or 0) for step in plan
               if not _node_answered(case, int(step.get("n") or 0))]
    if pending:
        return "шаги " + ", ".join("2." + str(n) for n in pending) + " не вынесены"
    return ""


def _node_answered(case, number: int) -> bool:
    """Шаг этапа 2 отработан: ответ ИИ есть и не устарел."""
    node = case.work_node("2." + str(int(number or 0)))
    return bool(str(node.get("answer", "") or "").strip()) and not node.get("stale")


def negative_steps(case) -> list:
    """Шаги цепочки, по которым ИИ ответил отрицательно (itogi для этапа 3)."""
    rows = []
    for step in _plan(case):
        number = int(step.get("n") or 0)
        answer = str(case.work_node("2." + str(number)).get("answer", "") or "")
        if answer and verdict_of(answer) == "negative":
            rows.append(number)
    return rows


def chain_progress(case) -> list:
    """Прогресс всех вариантов цепочки: [{letter, title, done, total, active}]."""
    rows = []
    active = str(getattr(case, "work_letter", "") or "")
    for chain in case.work_chains or []:
        steps = chain.get("steps") or []
        done = 0
        for index, _step in enumerate(steps, start=1):
            node = (chain.get("nodes") or {}).get(f"2.{index}") or {}
            if str(node.get("answer", "") or "").strip():
                done += 1
        rows.append({
            "letter": str(chain.get("letter", "")),
            "title": str(chain.get("title", "")),
            "why": str(chain.get("why", "")),
            "done": done,
            "total": len(steps),
            "active": str(chain.get("letter", "")) == active,
        })
    return rows


def overall_badge(case) -> str:
    """Короткая строка состояния для заголовка окна."""
    state = stage1_from_outcome(getattr(case, "outcome", ""))
    if not state:
        return "этап 1: не решён"
    if stage1_closes(state):
        return f"этап 1: {stage1_label(state)} · дело закрыто"
    if not _plan(case):
        return "этап 1: принятие · план этапа 2 не получен"
    number = int(case.next_work_step() or 0)
    total = len(_plan(case))
    if number:
        return (f"этап 2 — шаг {number} из {total} "
                f"(цепочка {getattr(case, 'work_letter', 'A')})")
    return "этап 3: итог по обращению"


# --------------------------------------------------------------------------- #
#  Итог шага по ответу ИИ
# --------------------------------------------------------------------------- #

NEGATIVE_MARKS = ("отказать", "отказано", "не подлежит", "не подтвержд",
                  "недостаточно", "прекратить", "прекращено", "не установлен",
                  "не выявлено")
POSITIVE_MARKS = ("признать виновн", "привлечь к ответственности",
                  "назначить штраф", "возбудить уголовное дело",
                  "удовлетворить", "истребовать", "вызвать на допрос",
                  "приостановить", "внести изменения", "установлено",
                  "подтверждено", "предать суду", "передать в суд")


def verdict_of(text: str) -> str:
    """Итог узла по резолютивной части ответа ИИ: positive / negative / пусто."""
    low = str(text or "").lower()
    if not low.strip():
        return ""
    marker = low.rfind("постановил")
    body = low[marker:] if marker >= 0 else low
    negative = any(mark in body for mark in NEGATIVE_MARKS)
    positive = any(mark in body for mark in POSITIVE_MARKS)
    if negative and not positive:
        return "negative"
    if positive:
        return "positive"
    if negative:
        return "negative"
    return ""


# --------------------------------------------------------------------------- #
#  Контекст для ИИ: память всей цепочки
# --------------------------------------------------------------------------- #

INPUT_PREVIEW = 600


def _short(text: str, limit: int = INPUT_PREVIEW) -> str:
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + " …"


def context_block(case, current: str = "") -> str:
    """Связный контекст дела для заявки в ИИ (v62).

    Пользователь: «работая на этапе 2.3, в ИИ внутри документа (.txt)
    отсылается информация из поля „Обращение“, ответ по „Этап 1“, ответ по
    „Этап 2.1“, „Этап 2.2"» — то есть ИИ должен помнить всю цепочку.
    Поле 1 текущего узла идёт целиком, пройденных — сокращённо, поле 2
    (ответ ИИ) — целиком: это вывод, на который он опирается.
    """
    lines = ["СВЕДЕНИЯ ПО ДЕЛУ (память предыдущих этапов):", ""]
    raw = str(case.appeal_raw or "").strip()
    if raw:
        lines.append("ОБРАЩЕНИЕ (текст целиком — во вложении «Обращение.txt»):")
        lines.append(_short(raw, 1200))
        lines.append("")
    state = stage1_from_outcome(getattr(case, "outcome", ""))
    node1 = case.work_node("1")
    if state:
        lines.append(f"ЭТАП 1 — решение: {stage1_label(state)}")
        if case.intake_basis:
            lines.append(f"Основание: {case.intake_basis}")
        if node1.get("input"):
            lines.append(f"Что ввёл прокурор: {_short(node1['input'])}")
        # v64: в контекст идёт только служебный блок этапа 1 — без цепочек
        # (они напечатаны ниже отдельными строками) и без рекомендаций (это
        # подсказка прокурору, ИИ она не нужна).
        answer1 = answer_for_context(case, "1")
        if answer1:
            lines.append("Ответ ИИ по этапу 1:")
            lines.append(answer1)
        lines.append("")
    if state != STATE_ACCEPT:
        return "\n".join(lines).rstrip() + "\n"
    chains = chain_progress(case)
    if chains:
        lines.append("ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2:")
        for row in chains:
            mark = "◀ активная" if row["active"] else ""
            lines.append(f"  {row['letter']}) {row['title']} — пройдено "
                         f"{row['done']} из {row['total']} {mark}".rstrip())
        lines.append("")
    for step in _plan(case):
        number = int(step.get("n") or 0)
        node = case.work_node(f"2.{number}")
        answer = answer_for_context(case, f"2.{number}")
        user_input = str(node.get("input", "") or "").strip()
        if not answer and not user_input:
            continue
        lines.append(f"ПОДЭТАП 2.{number} — {step.get('title', '')}"
                     f"{' (выполнен)' if node.get('done') else ''}")
        # Поле 1 текущего узла отдельно и целиком печатает заявка (node_request),
        # поэтому в контексте его не дублируем.
        if user_input and f"2.{number}" != str(current):
            lines.append("  Что стало известно: " + _short(user_input))
        if node.get("stale"):
            lines.append("  ВНИМАНИЕ: ввод прокурора изменён после ответа ИИ.")
        if answer:
            lines.append("  Ответ ИИ:")
            for line in answer.splitlines():
                lines.append("    " + line)
        lines.append("")
    node3 = case.work_node("3")
    if node3.get("input") or node3.get("answer"):
        lines.append("ЭТАП 3 — итог")
        if node3.get("input"):
            lines.append("  Что ввёл прокурор: " + str(node3["input"]).strip())
        answer3 = answer_for_context(case, "3")
        if answer3:
            lines.append("  Ответ ИИ:")
            for line in answer3.splitlines():
                lines.append("    " + line)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------- #
#  Человеческий вид поля 2 (ответ ИИ) — как в документе
# --------------------------------------------------------------------------- #

#: Поля документа в порядке постановления.
DOC_FIELDS: tuple = (
    ("doc_number", "Номер постановления"),
    ("doc_date", "Дата"),
    ("doc_type", "Вид документа"),
    ("author_name", "Постановление вынес"),
    ("author_rank", "Должность"),
    ("author_id", "Удостоверение прокурора"),
    ("city", "Город"),
    ("applicant", "Заявитель"),
    ("applicant_id", "ID заявителя"),
    ("appeal_date", "Дата обращения"),
    ("subject", "Предмет обращения"),
    ("offender", "В отношении"),
    ("offender_id", "Удостоверение"),
    ("offender_department", "Отдел сотрудника"),
    ("event_datetime", "Дата и время события"),
    ("event_place", "Место события"),
    ("evidence", "Доказательства"),
    ("violation_act", "Нарушенный акт"),
    ("violation_clause", "Пункт нарушения"),
    ("legal_basis", "Нормативное основание"),
    ("penalty", "Взыскание"),
)


def pretty_answer(doc, raw: str = "") -> str:
    """Ответ ИИ «по-человечески»: шапка документа, УСТАНОВИЛ, ПОСТАНОВИЛ.

    Пользователь: «сделай, чтобы пользователь не мог менять информацию в поле
    2, а только смотреть, располагай информацию в поле 2 в понятном виде без
    `"author_name": "Marcus Nomad"`, а как она должна стоять в документе».
    """
    lines: list = []
    values = {}
    if doc is not None:
        try:
            values = doc.to_dict()
        except Exception:
            values = {}
    for key, label in DOC_FIELDS:
        value = str(values.get(key, "") or "").strip()
        if value:
            lines.append(f"{label}: {value}")
    established = str(values.get("established", "") or "").strip()
    resolved = str(values.get("resolved", "") or "").strip()
    if established:
        lines.append("")
        lines.append("УСТАНОВИЛ:")
        lines.append(established)
    if resolved:
        lines.append("")
        lines.append("ПОСТАНОВИЛ:")
        lines.append(resolved)
    if lines:
        return "\n".join(lines)
    # Документ не разобран — показываем сам ответ ИИ без технических пометок.
    text = str(raw or "")
    for junk in ("===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ПОСТАНОВЛЕНИЯ===",
                 "===КОНЕЦ ОТВЕТА==="):
        text = text.replace(junk, "")
    return text.strip()
