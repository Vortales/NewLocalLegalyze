# -*- coding: utf-8 -*-
"""Разбор ответа Шага 2: постановление 0001-1, проверка, PNG (main._apply_gov_answer)."""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

ROUND = "Раунд 05 — Шаг 2, постановление (0001-1)"
KIND = "2.1"
PAGE = "r05_постановление_0001_1.txt"


def main() -> int:
    import gov_case as pcases
    import gov_modes as gmodes
    import ogp_stages
    import doc_render as prender
    import postanovlenie_prokuror_data as pgov

    S.answer_received("2.1")
    store = S.store()
    case = store.load("1")
    root = S.documents_root()
    rnd = S.CHAT / ROUND
    page = S.ensure_page(rnd, PAGE).read_text(encoding="utf-8")
    folder = pcases.node_folder(root, case, KIND,
                                doc_type="О возбуждении уголовного дела")
    request = (folder / "Заявка (постановление этапа).txt").read_text(
        encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="document")
    fields = json.loads((folder / "Заявка-поля.json").read_text(encoding="utf-8"))
    base = pgov.PostanovlenieProkurora.from_dict(fields.get("поля") or {})
    doc = pgov.parse_gov_answer(answer_text, base)
    if doc is None:
        print("ОТВЕТ НЕ ПОХОЖ НА ДОКУМЕНТ")
        return 1
    fixed = pcases.node_doc_number(case, KIND, doc.get("doc_number"))
    if fixed and str(doc.get("doc_number") or "") != fixed:
        print(f"номер исправлен клиентом: {doc.get('doc_number')} -> {fixed}")
        doc.doc_number = fixed
    doc.gov_mode = gmodes.normalize(S.MODE)
    doc.case_number = str(case.number or "")
    doc.case_stage_kind = pcases.stage_kind_for_node(KIND)
    doc.doc_stage = pcases.gov_stage_for_kind(doc.case_stage_kind)
    issues = pgov.check_gov_document(doc)
    pages = prender.render_document(doc, pgov.gov_assets(S.PROGRAM))
    stem = pcases.node_stem(case, KIND, doc.get("doc_number"), doc.get("doc_type"))
    stage_dir = pcases.node_folder(root, case, KIND, doc.get("doc_type"),
                                   doc_number=doc.get("doc_number"))
    paths = prender.save_pages(pages, stage_dir, stem, numbered=True)
    (stage_dir / "ИИ-ответ.txt").write_text(page, encoding="utf-8")
    (stage_dir / "ИИ-документ.txt").write_text(doc.to_document_txt(),
                                               encoding="utf-8")
    (stage_dir / "ИИ-поля.json").write_text(
        json.dumps(doc.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    if issues:
        (stage_dir / "Проверка.txt").write_text(
            "Замечания по постановлению Прокурора:\n\n"
            + "\n".join(f"{i}. {issue}" for i, issue in enumerate(issues, 1)),
            encoding="utf-8")
    verdict = ogp_stages.verdict_of(answer_text)
    case.mark_stage(doc.case_stage_kind, doc_number=doc.get("doc_number", ""),
                    png=str(paths[0]) if paths else "")
    case.set_work_node(KIND, answer=answer_text, stale=False, done=True,
                       doc_number=doc.get("doc_number", ""),
                       png=str(paths[0]) if paths else "",
                       when=datetime.now().strftime("%d.%m.%Y %H:%M"),
                       verdict=verdict)
    case.set_auto_document(KIND, "done")
    store.save(case)
    (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    print("номер:", doc.get("doc_number"), "| вид:", doc.get("doc_type"))
    print("замечаний:", len(issues), "| verdict:", verdict)
    for path in paths:
        print("PNG:", path.name, path.stat().st_size, "байт")
    print("следующий шаг:", case.next_work_step())
    S.dump("09_после_шага2", {"номер": doc.get("doc_number"),
                              "замечания": issues, "png": [str(p) for p in paths],
                              "итог_шага": pcases.step_outcome_lines(case, KIND)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
