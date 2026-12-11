# -*- coding: utf-8 -*-
"""Направление дела и следующие шаги — выбор прокурора (v85).

Пункты 4 и 7 «Обратная связь.docx» из выгрузки «Постановление_85.7z»:

* **п.4** — материал ушёл в Окружной суд, а нужен был офис Генерального
  прокурора. Адресат дела теперь спрашивается у прокурора ДО заявки «Дело»
  (решение пользователя `before_request`), а в заявку уходит дословно —
  строкой «ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите дословно):».
* **п.7** — те же вопросы о следующем этапе (суд / допрос / истребование
  информации) добавлены и в «Рассмотреть Обращение»: режим `review`
  обслуживает то же окно `PostanovlenieProkuroraDialog`, поэтому раунд один
  на оба режима. «Не переборщить»: раунд поднимается ОДИН раз на дело
  (`asked`), содержит не больше `MAX_QUESTIONS` вопросов, а вопросы, на
  которые ответ уже дан, повторно не задаются (решение пользователя
  `four_once`).

Модуль без Qt — как `dossier`, `gov_modes` и `ogp_stages`: все проверки
выпуска идут без запуска интерфейса.
"""
from __future__ import annotations

from datetime import datetime

#: Решение пользователя `four_once`: не больше четырёх вопросов за раунд.
MAX_QUESTIONS = 4

#: Ключи вопросов — по ним ответы пишутся в `case.direction["answers"]`.
KEY_DESTINATION = "destination"
KEY_COURT = "court"
KEY_INTERROGATION = "interrogation"
KEY_INFORMATION = "information"

#: Адресаты дела — канонические строки правил `dossier.DESTINATION_RULES`
#: (v81, `destination_checked`): по ним клиент сверяет строку ИИ «Дело
#: направляется в:» и ставит выбор прокурора при расхождении.
DESTINATION_OGP = "Офис Генерального прокурора штата Сан-Андреас"
DESTINATION_COURT = "Окружной Суд штата Сан-Андреас"

#: Служебные метки ответов «да»/«нет» в `case.direction["answers"]`.
YES = "да"
NO = "нет"

#: Подписи вариантов — то, что видит прокурор в окне «Направление дела».
COURT_OPTIONS = ("Да — передать дело в суд", "Нет — в суд не передавать")
INTERROGATION_OPTIONS = ("Да — вызвать на допрос", "Нет — допрос не назначать")
INFORMATION_OPTIONS = ("Да — истребовать информацию",
                       "Нет — информацию не истребовать")

#: Короткие названия шагов — для строк заявки и строки статуса.
STEP_TITLES = {
    KEY_COURT: "передача дела в суд",
    KEY_INTERROGATION: "вызов на допрос",
    KEY_INFORMATION: "истребование информации",
}

#: Состав раунда: порядок вопросов одинаков в обоих режимах окна
#: («Рассмотреть Обращение» и «Постановление Прокурора»).
QUESTIONS = (
    {
        "key": KEY_DESTINATION,
        "title": "Куда направить итоговое дело?",
        "hint": "Выбор уходит в заявку дословно: ИИ повторяет его в строке "
                "«Дело направляется в:», а клиент сверяет ответ и правит "
                "адресата при расхождении.",
        "options": (DESTINATION_OGP, DESTINATION_COURT),
        "many": False,
    },
    {
        "key": KEY_COURT,
        "title": "Нужен ли этап передачи дела в суд?",
        "hint": "Ответ попадает в заявку цепочки: ИИ учитывает его в вариантах "
                "этапа 2 и не предлагает шаг, который прокурор отклонил.",
        "options": COURT_OPTIONS,
        "many": False,
    },
    {
        "key": KEY_INTERROGATION,
        "title": "Нужен ли вызов на допрос?",
        "hint": "То же правило: «да» — ИИ закладывает допрос в цепочку, «нет» "
                "— не предлагает его повторно.",
        "options": INTERROGATION_OPTIONS,
        "many": False,
    },
    {
        "key": KEY_INFORMATION,
        "title": "Нужно ли истребовать информацию?",
        "hint": "«Да» — в цепочке появится постановление об истребовании "
                "сведений, «нет» — такой шаг не предлагается.",
        "options": INFORMATION_OPTIONS,
        "many": False,
    },
)

#: Заголовки строк заявки — их печатает клиент и повторяет ИИ.
DESTINATION_LINE = ("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите "
                    "дословно): ")
NEXT_STEPS_LINE = ("СЛЕДУЮЩИЕ ШАГИ (выбор прокурора — заложи их в цепочку "
                   "этапов):")
DECLINED_LINE = ("ЧЕГО ПРОКУРОР ОТКЛОНИЛ (эти шаги в цепочку не ставь и не "
                 "предлагай повторно):")


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def question(key: str) -> dict:
    """Спецификация вопроса по ключу (пустой словарь — вопроса нет)."""
    key = str(key or "").strip()
    for row in QUESTIONS:
        if row["key"] == key:
            return dict(row)
    return {}


def keys() -> tuple:
    """Ключи всех вопросов раунда — порядок показа в окне."""
    return tuple(row["key"] for row in QUESTIONS)


def questions(mode: str = "") -> list:
    """Вопросы раунда: не больше `MAX_QUESTIONS` (решение `four_once`).

    `mode` принят для симметрии с остальными модулями (`gov_modes`): состав
    раунда в «Рассмотреть Обращение» и в «Постановление Прокурора» один —
    п.7 обратной связи просит те же вопросы «аналогично».
    """
    rows = [dict(row) for row in QUESTIONS]
    return rows[:max(0, int(MAX_QUESTIONS))]


def answers(direction) -> dict:
    """Ответы раунда: {ключ вопроса: подпись выбранного варианта}."""
    row = dict(direction or {})
    raw = row.get("answers")
    prepared = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            key = str(key or "").strip()
            value = _clean(value)
            if key and value:
                prepared[key] = value
    return prepared


def answered(direction, key: str) -> bool:
    """На вопрос уже ответили — повторно он не задаётся (п.7)."""
    return bool(answers(direction).get(str(key or "").strip()))


def pending(direction, mode: str = "") -> list:
    """Вопросы без ответа — то, что окно покажет прокурору сейчас.

    Отвеченные вопросы исключаются: п.7 обратной связи — «не сделать так,
    чтобы на каждом уточнении задавались одни и те же вопросы, ответ на
    которые был дан».
    """
    rows = [row for row in questions(mode)
            if not answered(direction, row["key"])]
    return rows[:max(0, int(MAX_QUESTIONS))]


def due(direction, case=None, mode: str = "") -> bool:
    """Поднимать ли раунд направления дела (решение `before_request`).

    Повод: сведений достаточно — ИИ сказал, что «Дело» нужно
    (`case.dossier["need"]`), либо цепочка этапа 2 отработана
    (`case.work_done()`). Раунд поднимается один раз: после ответа (или
    отказа от выбора) `asked=True`, и заявка уходит без новой остановки.
    """
    row = dict(direction or {})
    if row.get("asked") or answers(row):
        return False
    if case is None:
        return False
    dossier_row = getattr(case, "dossier", None)
    need = _clean((dossier_row or {}).get("need")).lower()
    if need in ("yes", "да", "true", "1"):
        return True
    checker = getattr(case, "work_done", None)
    try:
        return bool(callable(checker) and checker())
    except Exception:
        return False


def normalize_choice(key: str, value) -> str:
    """Подпись варианта вопроса → служебная метка (`да` / `нет` / адресат)."""
    key = str(key or "").strip()
    text = _clean(value)
    if not text:
        return ""
    if key == KEY_DESTINATION:
        return text
    low = text.lower()
    if low.startswith("да"):
        return YES
    if low.startswith("нет"):
        return NO
    return text


def apply(direction, chosen, when: str = "") -> dict:
    """Записать ответы раунда в `case.direction` (объединяя со старыми).

    `set_dossier` и `set_work_node` в `gov_case` ОБЪЕДИНЯЮТ словарь — здесь то
    же правило: ответы дописываются, прежние не затираются, поэтому частично
    отвеченный раунд не теряет ввод прокурора.
    """
    row = dict(direction or {})
    merged = answers(row)
    for key, value in dict(chosen or {}).items():
        key = str(key or "").strip()
        mark = normalize_choice(key, value)
        if key and mark:
            merged[key] = mark
    row["answers"] = merged
    row["asked"] = True
    row["when"] = _clean(when) or datetime.now().strftime("%d.%m.%Y %H:%M")
    row["destination"] = destination(row)
    return row


def destination(direction) -> str:
    """Канонический адресат дела по выбору прокурора (пусто — выбора нет)."""
    choice = answers(direction).get(KEY_DESTINATION, "")
    if not choice:
        return ""
    try:
        import dossier
    except Exception:
        return choice
    canonical = dossier.destination_of(choice)
    return canonical or choice


def step_marks(direction) -> dict:
    """Метки «да»/«нет» по трём вопросам о следующих шагах."""
    rows = answers(direction)
    return {key: str(rows.get(key, "") or "").strip().lower()
            for key in (KEY_COURT, KEY_INTERROGATION, KEY_INFORMATION)}


def next_steps(direction) -> list:
    """Шаги, которые прокурор заказал («да»): короткие названия."""
    marks = step_marks(direction)
    return [STEP_TITLES[key] for key in STEP_TITLES if marks.get(key) == YES]


def declined_steps(direction) -> list:
    """Шаги, которые прокурор отклонил («нет») — ИИ их не предлагает."""
    marks = step_marks(direction)
    return [STEP_TITLES[key] for key in STEP_TITLES if marks.get(key) == NO]


def request_lines(direction) -> list:
    """Строки выбора прокурора для текста заявки (дела и цепочки)."""
    row = dict(direction or {})
    if not row.get("asked") and not answers(row):
        return []
    lines = []
    dest = destination(row)
    if dest:
        lines.append(DESTINATION_LINE + dest)
    steps = next_steps(row)
    if steps:
        lines.append(NEXT_STEPS_LINE)
        lines.extend("  " + step for step in steps)
    declined = declined_steps(row)
    if declined:
        lines.append(DECLINED_LINE)
        lines.extend("  " + step for step in declined)
    return lines


def summary(direction) -> str:
    """Одна строка для статуса формы: «Направление дела: …»."""
    row = dict(direction or {})
    if not row.get("asked") and not answers(row):
        return ""
    parts = []
    dest = destination(row)
    if dest:
        parts.append("дело — " + dest)
    steps = next_steps(row)
    if steps:
        parts.append("заказано: " + ", ".join(steps))
    declined = declined_steps(row)
    if declined:
        parts.append("отклонено: " + ", ".join(declined))
    if not parts:
        return "Направление дела: выбор прокурора не задан"
    return "Направление дела: " + "; ".join(parts)


def mismatch(direction, directed) -> str:
    """Строка расхождения адресата (п.4): ИИ напечатал не выбор прокурора."""
    want = destination(direction)
    got = _clean(directed)
    if not want or not got:
        return ""
    try:
        import dossier
    except Exception:
        return ""
    if dossier.destination_of(got) == want:
        return ""
    return ("ИИ напечатал адресата «" + got + "», а выбор прокурора — «"
            + want + "»")
