# -*- coding: utf-8 -*-
"""Прокурор нажимает «Дело» (узел «3», Шаг 3): заявка уточнения 3-2.

v88 `clarify_on_step_press`: нажатие итогового шага сначала шлёт раунд вопросов,
заявка «Дела» уходит после «Сведений достаточно».
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

PROSECUTOR = "Marcus Nomad"
KIND = "3"
ROUND = "Раунд 06 — Дело, уточнение (раунд 3-2)"


def main() -> int:
    import gov_case as cases
    import gov_modes as gmodes
    import gov_steps as steps
    import ogp_chain
    import ogp_stages
    import ai_request
    import pending_send as psend
    import instructions as instr

    store = S.store()
    case = store.load("1")
    rounds = len(ogp_stages.clarify_rounds(case, KIND))
    label = ogp_stages.shown_clarify_label(
        case, ogp_chain.clarify_round_label(KIND, rounds))
    doc_type = gmodes.DECREE_FINAL_TITLE
    folder = cases.node_folder(S.documents_root(), case, KIND, doc_type=doc_type)
    number = cases.reserve_dossier_number_for(store, case, KIND, PROSECUTOR)
    print("номер делопроизводства назначен:", number)
    request_text = cases.clarify_request(case, KIND, PROSECUTOR)
    request_name = cases.clarify_request_name(
        KIND, rounds, S.MODE, steps.plan_size(case))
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
    S.dump("10_заявка_3_2", {"метка": label, "файл": request_name,
                             "номер_дела": number, "знаков": len(request_text),
                             "очередь": meta})
    print("метка:", label, "| файл:", request_name, len(request_text), "знаков")
    print("очередь:", meta["режим_очереди"], meta["заголовок"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
