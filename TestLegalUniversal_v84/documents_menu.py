"""documents_menu.py — перечень организаций-разделов окна «Документы» (v80).

Пункт 4 обратной связи по выгрузке «Постановление_80.7z»
(«Обратная связь.docx»): окно «Документы» открывается перечнем
организаций-разделов, а уже внутри раздела — его документы.

    «Сделать перечень организаций-разделов: Los-Santos Police Department,
    Emergency Medical Service, Sheriff Department, Government, Weazel News,
    Federal Investigation Bureau, San-Andreas National Guard».

Здесь ТОЛЬКО данные: модуль не импортирует Qt, поэтому состав разделов,
подписи кнопок, подсказки и привязку ведомства к разделу проверяют тесты
без запуска интерфейса.

Решения пользователя по этому выпуску:

* `two_histories` — «Постановление IAD» живёт в двух разделах (LSPD и
  Sheriff Department), переключатель «Постановление выносит» убран,
  ведомство жёстко привязано к разделу: LSPD -> LSPD, Sheriff Department
  -> LSCSD. Номера, история и папки у ведомств по-прежнему свои.
* `all_active_empty_note` — все семь разделов видны и доступны; там, где
  документов пока нет, показывается подпись «Документов пока нет».
* `line_with_captions` — в Government деятельность прокурора и документ,
  который может подать каждый сотрудник, разделены чертой с подписями
  групп: «Деятельность прокурора» и «Может подать каждый сотрудник».
"""

from __future__ import annotations

# --------------------------------------------------------------------------- #
#  Группы документов внутри раздела
# --------------------------------------------------------------------------- #

#: Документы прокурора (надзорная деятельность и рассмотрение обращений).
GROUP_PROSECUTOR = "prosecutor"
#: Документы, которые подаёт любой сотрудник (не прокурор).
GROUP_ANY_OFFICER = "any_officer"
#: Раздел без групп: документы идут одним списком.
GROUP_NONE = ""

#: Подписи групп — печатаются над кнопками внутри раздела Government
#: (решение пользователя `line_with_captions`).
GROUP_TITLES: dict = {
    GROUP_PROSECUTOR: "Деятельность прокурора",
    GROUP_ANY_OFFICER: "Может подать каждый сотрудник",
}

# --------------------------------------------------------------------------- #
#  Действия: что открывает кнопка
# --------------------------------------------------------------------------- #

#: Постановление Internal Affairs Division с жёстко заданным ведомством.
ACTION_IAD = "iad"
#: «Рассмотреть Обращение» — прежнее «Постановление Прокурора» (v80).
ACTION_REVIEW_APPEAL = "review_appeal"
#: «Постановление Прокурора» — прокурор сам описывает ситуацию (v80, п. 4.1).
ACTION_PROSECUTOR_DECREE = "prosecutor_decree"
#: «Обращение в ОГП» — текст обращения в BB-коде (v60).
ACTION_APPEAL_OGP = "appeal_ogp"

#: Подпись в окне при разделе, где документов ещё нет.
EMPTY_NOTE = "Документов пока нет"

#: Короткая подсказка под перечнем организаций.
MENU_HINT = ("Выберите организацию, затем документ. "
             "Форма сама возьмёт данные из «Шаблон».")


def document(action: str, label: str, tooltip: str, department: str = "",
             group: str = GROUP_NONE) -> dict:
    """Описание одной кнопки раздела."""
    return {"action": action, "label": label, "tooltip": tooltip,
            "department": department, "group": group}


# --------------------------------------------------------------------------- #
#  Разделы-организации
# --------------------------------------------------------------------------- #

#: Порядок разделов в перечне — по тексту обратной связи.
ORGANIZATIONS: tuple = (
    {
        "key": "lspd",
        "title": "Los-Santos Police Department",
        "short": "LSPD",
        "documents": (
            document(ACTION_IAD, "Постановление IAD",
                     "Постановление Internal Affairs Division: выносится "
                     "от LSPD, ведомство выбирается разделом, а не в окне",
                     department="LSPD"),
        ),
    },
    {
        "key": "ems",
        "title": "Emergency Medical Service",
        "short": "EMS",
        "documents": (),
    },
    {
        "key": "sheriff",
        "title": "Sheriff Department",
        "short": "LSCSD",
        "documents": (
            document(ACTION_IAD, "Постановление IAD",
                     "Постановление Internal Affairs Division: выносится "
                     "от LSCSD, ведомство выбирается разделом, а не в окне",
                     department="LSCSD"),
        ),
    },
    {
        "key": "government",
        "title": "Government",
        "short": "ОГП",
        "documents": (
            document(ACTION_REVIEW_APPEAL, "Рассмотреть Обращение",
                     "Постановление по обращению в Офис Генерального "
                     "прокурора: цепочка этапов и итоговое «Дело» "
                     "(прежнее «Постановление Прокурора», v80)",
                     group=GROUP_PROSECUTOR),
            document(ACTION_PROSECUTOR_DECREE, "Постановление Прокурора",
                     "Надзорная деятельность: прокурор сам описывает "
                     "ситуацию, выносит постановления и формирует «Дело» "
                     "без обращения (v80, пункт 4.1)",
                     group=GROUP_PROSECUTOR),
            document(ACTION_APPEAL_OGP, "Обращение в ОГП",
                     "Обращение в Офис Генерального прокурора: вы описываете "
                     "ситуацию и доказательства, ИИ возвращает готовый текст "
                     "в BB-коде",
                     group=GROUP_ANY_OFFICER),
        ),
    },
    {
        "key": "weazel",
        "title": "Weazel News",
        "short": "WN",
        "documents": (),
    },
    {
        "key": "fib",
        "title": "Federal Investigation Bureau",
        "short": "FIB",
        "documents": (
            # v81 (`fib_id_stamp`): аналог IAD для LSCSD и LSPD — свой бланк
            # с гербом и печатью FIB, своей нумерацией и историей.
            document(ACTION_IAD, "Постановление ID",
                     "Постановление Internal Discipline: выносится от FIB, "
                     "ведомство выбирается разделом, а не в окне",
                     department="FIB"),
        ),
    },
    {
        "key": "guard",
        "title": "San-Andreas National Guard",
        "short": "SANG",
        "documents": (),
    },
)

#: Ключ раздела -> описание раздела.
BY_KEY: dict = {item["key"]: item for item in ORGANIZATIONS}


def organizations() -> list:
    """Перечень организаций-разделов в порядке показа."""
    return list(ORGANIZATIONS)


def organization(key: str) -> dict:
    """Раздел по ключу; неизвестный ключ — пустой раздел с тем же именем."""
    found = BY_KEY.get(str(key or ""))
    if found is not None:
        return found
    return {"key": str(key or ""), "title": str(key or ""), "short": "",
            "documents": ()}


def documents_of(key: str) -> list:
    """Документы раздела (пустой список, если документов пока нет)."""
    return list(organization(key)["documents"])


def organization_title(key: str) -> str:
    """Полное название организации для заголовков и журнала."""
    return str(organization(key)["title"])


def groups_of(key: str) -> list:
    """Порядок групп раздела: сначала прокурор, затем «каждый сотрудник».

    Разделы без групп дают один пустой ключ группы — так окно рисует
    документы одним списком, без подписей и черты.
    """
    order = []
    for item in documents_of(key):
        group = str(item.get("group") or GROUP_NONE)
        if group not in order:
            order.append(group)
    return order or [GROUP_NONE]


def documents_in_group(key: str, group: str) -> list:
    """Документы одной группы раздела — в порядке каталога."""
    wanted = str(group or GROUP_NONE)
    return [item for item in documents_of(key)
            if str(item.get("group") or GROUP_NONE) == wanted]


def needs_divider(key: str) -> bool:
    """Нужна ли черта между группами раздела (решение `line_with_captions`).

    Черта показывается только там, где групп больше одной — сейчас это
    Government: деятельность прокурора и обращение, которое подаёт любой
    сотрудник.
    """
    groups = [group for group in groups_of(key) if group]
    return len(groups) > 1


def department_for_action(key: str, action: str) -> str:
    """Ведомство, жёстко привязанное к разделу (решение `two_histories`).

    «Постановление IAD» берёт ведомство из раздела: LSPD -> LSPD,
    Sheriff Department -> LSCSD. Для остальных действий ведомство не
    задаётся — у них свой профиль бланка.
    """
    if str(action) != ACTION_IAD:
        return ""
    for item in documents_of(key):
        if str(item["action"]) == ACTION_IAD:
            return str(item["department"])
    return ""


def organization_of_department(department: str) -> str:
    """Раздел, которому принадлежит ведомство: LSPD -> lspd, LSCSD -> sheriff.

    Нужно для заголовка окна и журнала: по ведомству восстанавливаем,
    из какого раздела открыт документ.
    """
    wanted = str(department or "").strip().upper()
    for item in ORGANIZATIONS:
        for doc in item["documents"]:
            if str(doc["department"]).upper() == wanted and wanted:
                return str(item["key"])
    return ""
