# -*- coding: utf-8 -*-
"""Ответ «Сведений достаточно» раунда 3-3 и автозаявка итогового «Дела».

Повторяет ветку `enough_ai` обработчика `_apply_gov_clarify` для узла «3»:
уточнения закрыты, клиент сам шлёт заявку «Дела» (`_gov_dossier_request`).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

PROSECUTOR = "Marcus Nomad"
KIND = "3"
ROUND_ANSWER = "Раунд 07 — Дело, уточнение (раунд 3-3, ответы)"
ROUND_DOC = "Раунд 08 — Дело (итоговое), заявка и ответ"
PAGE = "r07_достаточно_3_3.txt"


def main() -> int:
    import gov_case as pcases
    import gov_modes as gmodes
    import gov_steps as gsteps
    import ogp_stages
    import ai_request
    import pending_send as psend
    import instructions as instr
    import dossier
    import doc_layout as dl
    import postanovlenie_prokuror_data as pgov

    S.answer_received("3")
    store = S.store()
    case = store.load("1")

    # 1. Ответ «сведений достаточно» раунда 3-3.
    rnd_ans = S.CHAT / ROUND_ANSWER
    page = S.ensure_page(rnd_ans, PAGE).read_text(encoding="utf-8")
    folder = pcases.node_folder(S.documents_root(), case, KIND,
                                doc_type=gmodes.DECREE_FINAL_TITLE)
    request = (folder / "Уточнение 3-3.txt").read_text(encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="") or page
    rounds_before = len(ogp_stages.clarify_rounds(case, KIND))
    row = case.apply_clarify_answer(KIND, answer_text, raw=page)
    enough_ai = bool(case.clarify_node(KIND).get("enough_ai")) \
        and not (row.get("questions") or [])
    name = pcases.clarify_request_name(KIND, rounds_before, S.MODE,
                                       gsteps.plan_size(case))
    (folder / (name[:-4] + " (ИИ-ответ).txt")).write_text(page, encoding="utf-8")
    (rnd_ans / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    store.save(case)
    print("раунд 3-3: вопросов", len(row.get("questions") or []),
          "| enough_ai:", enough_ai)

    # 2. Автозаявка итогового «Дела» (путь main._gov_dossier_request).
    if not case.dossier_due():
        print("дело не запрошено: dossier_due() = False")
        return 1
    root = S.documents_root()
    number = pcases.reserve_dossier_number_for(store, case, KIND, PROSECUTOR)
    parts = max(1, min(int(dossier.parts_for_volume(
        dossier.case_material_volume(case)) or 1), 3))
    dfolder = dl.case_dir(root, case.number, getattr(case, "doc_base", ""),
                          mode=S.MODE) / "Дело — итог"
    dfolder.mkdir(parents=True, exist_ok=True)
    request_text = dossier.dossier_request(case, PROSECUTOR, number=number,
                                           part=1, parts=parts, mode=S.MODE)
    request_name = ("Заявка (итоговое дело).txt" if parts <= 1
                    else f"Заявка (дело, часть 1 из {parts}).txt")
    request_path = dfolder / request_name
    request_path.write_text(request_text, encoding="utf-8")
    appeal_path = ai_request.write_appeal_file(
        dfolder, str(case.appeal_raw or ""), mode=S.MODE)
    stage_kind = pcases.STAGE_MEASURE
    doc_type = "Дело по постановлению"
    record = psend.build_record(
        kind="dossier", request_text=request_text,
        message_text=ai_request.document_message(
            request_path.name, appeal_path.name, mode=S.MODE),
        appeal_path=str(appeal_path), appeal_text=str(case.appeal_raw or ""),
        source_path=str(request_path), case_number=str(case.number),
        stage_kind=stage_kind, stage_index=case.stage_number(stage_kind),
        doc_type=doc_type, document_kind="gov", mode=S.MODE,
        section=instr.SECTION_GOVERNMENT, node_kind=KIND,
        title=f"Дело · Ситуация №{case.number}")
    meta = S.queue_record(record)
    case.set_dossier(request=request_text, number=number, parts=parts, part=1)
    store.save(case)

    rnd = S.round_dir(ROUND_DOC)
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(), appeal_path, request_path])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)
    S.dump("13_заявка_дела", {"номер": number, "частей": parts,
                              "знаков": len(request_text), "очередь": meta,
                              "папка": str(dfolder)})
    print("номер дела:", number, "| частей:", parts)
    print("заявка:", request_path.name, len(request_text), "знаков")
    print("папка дела:", dfolder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
