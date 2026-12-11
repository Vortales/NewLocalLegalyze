# -*- coding: utf-8 -*-
"""Обвязка симуляции «Постановление по ситуации» (выпуск v91, 2.47.0).

Задача обвязки — вести себя как клиент программы: теми же функциями выпуска
`TestLegalUniversal_v91` создавать те же файлы (заявки, вложения, дело
`case.json`, PNG, HTML) и раскладывать переписку по папкам раундов в
`симуляция/Переписка/`. Журнал диагностики НЕ ведётся (условие симуляции).

Ответы ИИ пишет человек-оператор строго по файлам раунда; обвязка только
разбирает их теми же функциями, что и клиент.
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent          # …/симуляция
REPO = SIM.parent                                      # корень репозитория
PROGRAM = REPO / "TestLegalUniversal_v91"              # действующий выпуск
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

DOCS = SIM / "Документы"          # «выбранная папка» клиента (postanovlenie_dir)
CHAT = SIM / "Переписка"          # один раунд = одна папка

MODE = "decree"

#: Данные персонажа-прокурора: ровно шесть основных полей бланка (config.py).
TEMPLATE = {
    "Name": "Marcus Nomad",
    "ID": "85028",
    "Fraction": "Офис Генерального прокурора штата Сан-Андреас",
    "Rang": "Прокурор",
    "Department": "Офис Генерального прокурора",
    "JobTitle": "Прокурор штата Сан-Андреас",
    "GovDocPrefix": "AG",
}

#: Файлы, которые клиент прикладывает к КАЖДОЙ заявке (ТЗ 1.3 + v90 `by_section`).
PROMPT_PDF = REPO / "Memphis.pdf"
PROMPT_SOURCE = REPO / "Для новой версии" / "Текущий промт" / "promt 1.56.txt"


def _imports():
    import config as cfgmod
    import gov_case as cases
    import gov_modes as modes
    import instructions as instr
    import ai_request
    import pending_send as psend
    return cfgmod, cases, modes, instr, ai_request, psend


def config() -> dict:
    """Конфиг клиента симуляции: папка постановлений + шаблон персонажа."""
    return {
        "selected_prompt": str(PROMPT_SOURCE),
        "template": dict(TEMPLATE),
        "postanovlenie_dir": str(DOCS),
        "legal_polish": True,
    }


def template_file() -> Path:
    """`Шаблон.txt` — пишет сам выпуск (config.write_template_file)."""
    import config as cfgmod
    return cfgmod.write_template_file(TEMPLATE)


def store():
    """Хранилище дел надзорного режима: `Документы/cases_decree/<номер>/`."""
    import gov_case as cases
    return cases.GovCaseStore(DOCS, MODE)


def documents_root() -> Path:
    """Корень документов — там клиент держит запись отложенной отправки."""
    import config as cfgmod
    return Path(cfgmod.postanovlenie_dir(config()))


# --------------------------------------------------------------------------- #
#  Папка раунда переписки
# --------------------------------------------------------------------------- #

def round_dir(name: str) -> Path:
    """Папка раунда: `Переписка/<порядок>. <название>/`."""
    folder = CHAT / name
    (folder / "Вложения").mkdir(parents=True, exist_ok=True)
    return folder


def attach(folder: Path, sources, names=None) -> list:
    """Кладёт копии вложений в папку раунда (имена — как в чате клиента)."""
    folder = Path(folder)
    target = folder / "Вложения"
    target.mkdir(parents=True, exist_ok=True)
    if isinstance(sources, (str, Path)):
        sources = [sources]
    names = list(names or [])
    written = []
    for index, source in enumerate(sources):
        source = Path(source)
        name = names[index] if index < len(names) else source.name
        path = target / name
        if source.suffix.lower() == ".txt":
            path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            shutil.copy2(source, path)
        written.append(path)
    # Список вложений — накопительный: к одной заявке клиент прикладывает и
    # промт с шаблоном, и файлы инструкций раздела (несколько вызовов attach).
    listed = sorted(target.iterdir(), key=lambda p: p.name)
    (folder / "Вложения — список.txt").write_text(
        "Вложения чата (как их прикрепляет клиент):\n\n"
        + "".join(f"{i}. {p.name} — {p.stat().st_size} байт\n"
                  for i, p in enumerate(listed, 1)),
        encoding="utf-8")
    return written


def attach_instructions(folder: Path, section: str = "government") -> list:
    """Два файла инструкций раздела: общий + Government (v90 `by_section`)."""
    import instructions as instr
    paths = instr.paths_for(section)
    return attach(folder, paths)


def save_message(folder: Path, text: str) -> Path:
    """Короткое сообщение, которое клиент вставляет в поле ввода чата."""
    path = Path(folder) / "Сообщение в чат.txt"
    path.write_text(str(text).replace("\r\n", "\n"), encoding="utf-8")
    return path


def save_answer(folder: Path, text: str) -> Path:
    """Ответ ИИ (пишет оператор) — как его видит клиент на странице чата."""
    path = Path(folder) / "Ответ ИИ.txt"
    path.write_text(str(text).replace("\r\n", "\n"), encoding="utf-8")
    return path


def read_answer(folder: Path) -> str:
    path = Path(folder) / "Ответ ИИ.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


#: Канонические страницы чата с ответами ИИ (пишет оператор-«ИИ» один раз).
AI_PAGES = Path(__file__).resolve().parent / "ответы_ИИ"


def ensure_page(folder: Path, source: str) -> Path:
    """Страница чата раунда: из папки раунда или копия из `ответы_ИИ`."""
    page = Path(folder) / "Страница чата.txt"
    if not page.exists():
        shutil.copy2(AI_PAGES / source, page)
    return page


def queue_record(record: dict) -> Path:
    """Запись отложенной отправки — как её сохраняет клиент (pending_send)."""
    import pending_send as psend
    root = documents_root()
    mode, record = psend.enqueue(root, record)
    path = psend.record_path(root)
    meta = {
        "режим_очереди": mode,
        "файл_записи": str(path),
        "заголовок": psend.describe(record),
        "узел": psend.record_node(record),
        "роль": psend.record_role(record),
        "дело": str(record.get("case_number") or ""),
        "раздел_инструкций": str(record.get("section") or ""),
        "файл_заявки": str(record.get("source_path") or ""),
        "вложение": str(record.get("appeal_path") or ""),
        "сообщение_чата": str(record.get("message_text") or ""),
    }
    return meta


def restart_pending(record: dict) -> dict:
    """Перезапуск отложенной отправки — как `main._on_pending_send_restart` (:6758).

    Повтор заявки (автоповтор дела, «Повторить отправку») клиент НЕ ставит в
    очередь заново: `psend.enqueue` (:285) увидел бы ту же заявку активной и
    вернул `duplicate`. Он переводит существующую запись в состояние `waiting`
    и сохраняет её `psend.save`, а отправка уходит после перезапуска чата.
    """
    import pending_send as psend
    root = documents_root()
    record = dict(record or {})
    record["state"] = psend.STATE_WAITING
    psend.save(root, record)
    return {
        "режим_очереди": "restart (waiting)",
        "файл_записи": str(psend.record_path(root)),
        "заголовок": psend.describe(record),
        "узел": psend.record_node(record),
        "роль": psend.record_role(record),
        "перезапусков": int(record.get("restarts") or 0),
    }


def answer_received(node: str = "") -> str:
    """Ответ ИИ разобран — клиент убирает запись отправки (`main.py:6896`).

    Запись живёт на диске в состоянии `sent` до разбора ответа и занимает
    слот (`is_busy`), поэтому следующая заявка без этого шага вставала бы в
    очередь (`queued`), а не в слот.
    """
    import pending_send as psend
    root = documents_root()
    record = psend.load(root) or {}
    if not record:
        return ""
    saved_node = psend.record_node(record)
    if node and saved_node and saved_node != str(node):
        return ""
    title = psend.describe(record)
    psend.clear(root)
    return title


def stamp() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")


def case_folder(case) -> Path:
    return store().folder(case.number)


def dump(name: str, data) -> Path:
    """Служебный снимок состояния (что видит форма) — в `программа/`."""
    path = Path(__file__).resolve().parent / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
    return path
