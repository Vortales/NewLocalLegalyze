# -*- coding: utf-8 -*-
"""Ответ «Сведений достаточно» раунда 2-3 и автозаявка постановления Шага 2.

Повторяет ветку `enough_ai` обработчика `_apply_gov_clarify`: констатация ИИ
закрывает уточнения узла, и клиент САМ шлёт заявку постановления этого шага
(v88, решение `auto_form`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

PROSECUTOR = "Marcus Nomad"
KIND = "2.1"
ROUND_ANSWER = "Раунд 04 — Шаг 2, уточнение (раунд 2-3, ответы)"
ROUND_DOC = "Раунд 05 — Шаг 2, постановление (0001-1)"
PAGE = "r04_достаточно_2_3.txt"


def main() -> int:
    import gov_case as pcases
    import gov_modes as gmodes
    import gov_steps as gsteps
    import ogp_stages
    import ai_request
    import pending_send as psend
    import instructions as instr
    import postanovlenie_prokuror_data as pgov

    S.answer_received("2.1")
    store = S.store()
    case = store.load("1")
    # Прокурор в окне «Цепочка шагов» выбирает вариант A: адаптивный вариант
    # засеян мусорной цепочкой раунда 1 (расхождение Р1), работать в нём нельзя.
    if str(case.work_letter or "") != "A":
        print("выбор варианта цепочки:", case.work_letter, "-> A")
        case.use_chain("A")
        store.save(case)

    # 1. Ответ «сведений достаточно» раунда 2-3.
    rnd_ans = S.CHAT / ROUND_ANSWER
    page = S.ensure_page(rnd_ans, PAGE).read_text(encoding="utf-8")
    folder = pcases.node_folder(S.documents_root(), case, KIND,
                                doc_type="О возбуждении уголовного дела")
    request = (folder / "Уточнение 2-3.txt").read_text(encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="") or page
    rounds_before = len(ogp_stages.clarify_rounds(case, KIND))
    row = case.apply_clarify_answer(KIND, answer_text, raw=page)
    enough_ai = bool(case.clarify_node(KIND).get("enough_ai")) \
        and not (row.get("questions") or [])
    name = pcases.clarify_request_name(KIND, rounds_before, S.MODE,
                                       gsteps.plan_size(case))
    (folder / (name[:-4] + " (ИИ-ответ).txt")).write_text(page, encoding="utf-8")
    (rnd_ans / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    print("раунд 2-3: вопросов", len(row.get("questions") or []),
          "| enough_ai:", enough_ai)

    # 2. Автозаявка постановления Шага 2 (v88 `auto_form`).
    doc_type = ""
    for item in case.current_plan() or []:
        if int(item.get("n") or 0) == int(KIND.split(".")[-1]):
            doc_type = str(item.get("title") or item.get("kind") or "")
            break
    doc_type = gmodes.decree_clean_title(doc_type)
    root = S.documents_root()
    node_folder = pcases.node_folder(root, case, KIND, doc_type)
    pcases.reserve_dossier_number_for(store, case, KIND, PROSECUTOR)
    request_text = pcases.node_document_request(case, KIND, PROSECUTOR)
    request_path = node_folder / "Заявка (постановление этапа).txt"
    request_path.write_text(request_text, encoding="utf-8")
    doc = pgov.PostanovlenieProkurora()
    doc.apply_keywords(dict(getattr(case, "intake_fields", {}) or {}))
    doc.case_number = str(case.number or "")
    doc.case_stage_kind = pcases.stage_kind_for_node(KIND)
    doc.doc_stage = pcases.gov_stage_for_kind(doc.case_stage_kind)
    doc.gov_mode = gmodes.normalize(S.MODE)
    number = pcases.node_doc_number(case, KIND, doc.get("doc_number"))
    if number:
        doc.doc_number = number
    if doc_type:
        doc.doc_type = doc_type
    (node_folder / "Заявка-поля.json").write_text(
        json.dumps({"поля": doc.to_dict()}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    appeal_path = ai_request.write_appeal_file(
        node_folder, str(case.appeal_raw or ""), mode=S.MODE)
    shown_genitive = (gsteps.caption_genitive_of(
        gsteps.number_by_case(case, KIND)) or gsteps.caption_by_case(case, KIND))
    record = psend.build_record(
        kind="document", role=psend.ROLE_AUTO_DOCUMENT,
        request_text=request_text,
        message_text=ai_request.document_message(
            request_path.name, appeal_path.name, mode=S.MODE),
        appeal_path=str(appeal_path), appeal_text=str(case.appeal_raw or ""),
        source_path=str(request_path), case_number=str(case.number),
        stage_kind=doc.case_stage_kind,
        stage_index=case.stage_number(doc.case_stage_kind),
        doc_type=doc.doc_type, document_kind="gov", mode=S.MODE,
        section=instr.SECTION_GOVERNMENT, node_kind=KIND,
        title=f"Постановление {shown_genitive} (автоматически) · "
              f"{gmodes.case_ref(S.MODE, case.number)}")
    meta = S.queue_record(record)
    case.set_auto_document(KIND, "requested")
    store.save(case)

    rnd = S.round_dir(ROUND_DOC)
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(), appeal_path, request_path])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)
    S.dump("08_автозаявка_шага2", {
        "номер": doc.doc_number, "вид": doc.doc_type,
        "знаков": len(request_text), "очередь": meta,
        "уточнения_закрыты": bool(case.clarify_node(KIND).get("closed"))})
    print("автозаявка:", request_path.name, len(request_text), "знаков")
    print("номер постановления:", doc.doc_number, "| вид:", doc.doc_type)
    print("очередь:", meta["режим_очереди"], meta["заголовок"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
