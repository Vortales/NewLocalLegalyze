# -*- coding: utf-8 -*-
"""Раунд 1 узла «Описание ситуации»: «Проверка ИИ» в режиме постановления.

Повторяет путь клиента (postanovlenie_prokuror_ui._on_check_ai →
pending_send): дело `cases_decree/1`, «Описание ситуации.txt»,
«Проверка ситуации (заявка).txt», запись отложенной отправки и папка раунда
переписки с четырьмя вложениями.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

SITUATION = """Я в ходе надзора зафиксировал на свою бодикамеру как сотрудник LSPD с ОПЗ 1000
отказался предоставлять адвокату Marcus Nomad (идентификационная карта 85028)
видеофиксацию задержания."""

PROSECUTOR = "Marcus Nomad"


def main() -> int:
    import gov_case as cases
    import ai_request
    import pending_send as psend
    import instructions as instr

    S.template_file()
    store = S.store()
    case = store.open_or_create(SITUATION)
    case.appeal_raw = SITUATION
    # Форма окна ставит режим дела при открытии (postanovlenie_prokuror_ui:602
    # `self.case.mode = self.mode`): без него заявка узла печатается языком
    # рассмотрения обращения.
    case.mode = S.MODE
    store.save(case)
    folder = store.folder(case.number)
    folder.mkdir(parents=True, exist_ok=True)

    # 1. Текст заявки (тот же вызов, что делает форма).
    text = cases.intake_request(case, PROSECUTOR, mode=S.MODE)
    request_path = folder / "Проверка ситуации (заявка).txt"
    request_path.write_text(text, encoding="utf-8")

    # 2. Вложение с описанием ситуации.
    appeal_path = ai_request.write_appeal_file(folder, SITUATION, mode=S.MODE)

    # 3. Запись отложенной отправки (очередь клиента).
    record = psend.build_record(
        kind="intake", request_text=text,
        message_text=ai_request.intake_message(appeal_path.name, mode=S.MODE),
        appeal_path=str(appeal_path),
        appeal_text=SITUATION,
        source_path=str(request_path),
        case_number=str(case.number),
        stage_kind=cases.STAGE_INTAKE,
        stage_index=case.stage_number(cases.STAGE_INTAKE),
        document_kind="gov",
        mode=S.MODE,
        section=instr.SECTION_GOVERNMENT,
        node_kind="1",
        title="Проверка ситуации №" + str(case.number))
    meta = S.queue_record(record)

    # 4. Папка раунда переписки: сообщение + четыре вложения.
    rnd = S.round_dir("Раунд 01 — Описание ситуации, проверка полноты")
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(), appeal_path, request_path])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)

    S.dump("01_дело", {"дело": case.number, "папка": str(folder),
                       "doc_base": case.doc_base, "очередь": meta,
                       "заявка_знаков": len(text)})
    print("дело №", case.number)
    print("папка дела:", folder)
    print("заявка:", request_path, len(text), "знаков")
    print("вложение:", appeal_path)
    print("раунд:", rnd)
    print("очередь:", meta["режим_очереди"], meta["заголовок"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
