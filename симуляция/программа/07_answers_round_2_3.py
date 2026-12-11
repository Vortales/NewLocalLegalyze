# -*- coding: utf-8 -*-
"""Ответы прокурора на вопросы раунда 2-2 и заявка раунда 2-3 узла «2.1».

Повторяет «Отправить ответы» формы: `set_clarify_answers` → `_send_clarify_request`
(раунд 2-3 несёт ответы раунда 2-2 разделом «УТОЧНЕНИЯ ШАГОВ»).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

PROSECUTOR = "Marcus Nomad"
KIND = "2.1"
ROUND = "Раунд 04 — Шаг 2, уточнение (раунд 2-3, ответы)"

ANSWERS = [
    {"n": 1, "chosen": ["Ответы раунда 1-2 закрывают пробелы описания: работать "
                        "по имеющейся видеозаписи с нагрудной бодикамеры прокурора"]},
    {"n": 2, "chosen": ["Дополнительные материалы не истребуются: достаточно "
                        "видеозаписи с нагрудной бодикамеры прокурора"]},
    {"n": 3, "chosen": ["Нет, видеозаписи с нагрудной бодикамеры прокурора "
                        "достаточно: допрос сотрудника не требуется"]},
    {"n": 4, "chosen": ["Лишение свободы сроком от 4 до 5 лет по части 1 статьи "
                        "16.1 Уголовного кодекса штата Сан-Андреас"]},
    {"n": 5, "chosen": ["Оставить в производстве Офиса Генерального прокурора "
                        "штата Сан-Андреас"]},
]


def main() -> int:
    import gov_case as cases
    import gov_steps as steps
    import ogp_chain
    import ogp_stages
    import ai_request
    import pending_send as psend
    import instructions as instr

    store = S.store()
    case = store.load("1")
    node = case.clarify_node(KIND)
    rounds = node.get("rounds") or []
    questions = (rounds[-1].get("questions") if rounds else []) or []
    by_n = {int(q.get("n") or 0): str(q.get("text") or "") for q in questions}
    rows = [{"n": row["n"], "question": by_n.get(row["n"], ""),
             "chosen": row.get("chosen") or [], "own": row.get("own", "")}
            for row in ANSWERS]
    last = case.set_clarify_answers(KIND, rows, "")
    store.save(case)
    print("ответов записано:", len(last.get("answers") or []))

    rounds_now = len(ogp_stages.clarify_rounds(case, KIND))
    label = ogp_stages.shown_clarify_label(
        case, ogp_chain.clarify_round_label(KIND, rounds_now))
    doc_type = "О возбуждении уголовного дела"
    folder = cases.node_folder(S.documents_root(), case, KIND, doc_type=doc_type)
    cases.reserve_dossier_number_for(store, case, KIND, PROSECUTOR)
    request_text = cases.clarify_request(case, KIND, PROSECUTOR)
    request_name = cases.clarify_request_name(
        KIND, rounds_now, S.MODE, steps.plan_size(case))
    request_path = folder / request_name
    request_path.write_text(request_text, encoding="utf-8")
    appeal_path = ai_request.write_appeal_file(
        folder, str(case.appeal_raw or ""), mode=S.MODE)
    stage_kind = cases.stage_kind_for_node(KIND)
    record = psend.build_record(
        kind="clarify", request_text=request_text,
        message_text=ai_request.clarify_message(
            request_path.name, appeal_path.name, mode=S.MODE),
        appeal_path=str(appeal_path), appeal_text=str(case.appeal_raw or ""),
        source_path=str(request_path), case_number=str(case.number),
        stage_kind=stage_kind, stage_index=case.stage_number(stage_kind),
        doc_type=doc_type, document_kind="gov", mode=S.MODE,
        section=instr.SECTION_GOVERNMENT, node_kind=KIND,
        title=f"{steps.caption_by_case(case, KIND)} — уточнение "
              f"(раунд {label}) · Ситуация №{case.number}")
    meta = S.queue_record(record)
    rnd = S.round_dir(ROUND)
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(), appeal_path, request_path])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)
    S.dump("07_заявка_2_3", {"метка": label, "файл": request_name,
                             "знаков": len(request_text), "очередь": meta})
    print("заявка:", request_name, len(request_text), "знаков")
    print("очередь:", meta["режим_очереди"], meta["заголовок"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
