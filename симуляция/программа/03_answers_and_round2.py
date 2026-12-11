# -*- coding: utf-8 -*-
"""Ответы прокурора на вопросы раунда 1 и заявка раунда 2 (цепочки).

Повторяет путь клиента: окно «Уточнение» → «Отправить ответы» →
`_collect_clarify_answers` (`set_clarify_answers`) → `_send_gap_chains_request`
(`intake_request(..., round2=True)` → «Проверка ситуации (цепочки, заявка).txt»).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

PROSECUTOR = "Marcus Nomad"
ROUND2 = "Раунд 02 — Описание ситуации, цепочки постановлений"

#: Ответы прокурора (как человек в окне «Уточнение»): варианты + свой текст.
ANSWERS = [
    {"n": 1, "own": "Donald Mythic, звание Major, отдел K9 Los Santos Police "
                    "Department; данные видны на записи бодикамеры и в рапорте "
                    "дежурного"},
    {"n": 2, "own": "Amae Stifler, идентификационная карта № 100, статья 17.6 "
                    "Уголовного кодекса штата Сан-Андреас"},
    {"n": 3, "own": "11.12.2026 около 16:00, допросная Мишн Роу Los Santos "
                    "Police Department"},
    {"n": 4, "chosen": [
        "Да, на записи видны предъявление лицензии частного адвоката и "
        "заявленное требование о предоставлении видеофиксации задержания"],
     "own": "тайм-код 02:00 записи бодикамеры"},
    {"n": 5, "chosen": [
        "Зафиксирован прямой устный отказ предоставить видеофиксацию "
        "задержания, причина отказа сотрудником не названа"],
     "own": "тайм-код 01:00; на тайм-коде 03:10 сотрудник поместил "
            "задержанного под арест"},
    {"n": 6, "chosen": [
        "Других материалов нет: в распоряжении только видеозапись с нагрудной "
        "бодикамеры прокурора"]},
]

KNOWN = ("Событие зафиксировано моей нагрудной бодикамерой полностью: на "
         "тайм-коде 01:00 — прямой отказ сотрудника Donald Mythic выдать "
         "видеофиксацию задержания, на тайм-коде 02:00 — частный адвокат "
         "Marcus Nomad предъявляет лицензию и заявляет требование, на "
         "тайм-коде 03:10 — задержанного Amae Stifler помещают под арест по "
         "статье 17.6 УК штата Сан-Андреас.")


def main() -> int:
    import gov_case as cases
    import ai_request
    import pending_send as psend
    import instructions as instr

    store = S.store()
    case = store.load("1")
    folder = store.folder(case.number)

    # 1. «Отправить ответы»: ответы — в дело.
    node = case.clarify_node("1")
    rounds = node.get("rounds") or []
    questions = (rounds[-1].get("questions") if rounds else []) or []
    by_n = {int(q.get("n") or 0): str(q.get("text") or "") for q in questions}
    rows = []
    for row in ANSWERS:
        rows.append({"n": row["n"], "question": by_n.get(row["n"], ""),
                     "chosen": row.get("chosen") or [],
                     "own": row.get("own", "")})
    last = case.set_clarify_answers("1", rows, KNOWN)
    store.save(case)
    print("ответов записано:", len(last.get("answers") or []),
          "| свободный ввод:", len(KNOWN), "знаков")

    # 2. Заявка раунда 2 — цепочка постановлений.
    text = cases.intake_request(case, PROSECUTOR, mode=S.MODE, round2=True)
    request_path = folder / "Проверка ситуации (цепочки, заявка).txt"
    request_path.write_text(text, encoding="utf-8")
    appeal_path = ai_request.write_appeal_file(
        folder, str(case.appeal_raw or ""), mode=S.MODE)
    record = psend.build_record(
        kind="intake", request_text=text,
        message_text=ai_request.intake_message(
            appeal_path.name, mode=S.MODE, round2=True),
        appeal_path=str(appeal_path),
        appeal_text=str(case.appeal_raw or ""),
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

    rnd = S.round_dir(ROUND2)
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(), appeal_path, request_path])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)

    S.dump("03_ответы_раунда1", {"дело": case.number,
                                 "узел_1": case.clarify_node("1"),
                                 "очередь": meta})
    print("заявка:", request_path.name, len(text), "знаков")
    print("раунд:", rnd)
    print("очередь:", meta["режим_очереди"], meta["заголовок"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
