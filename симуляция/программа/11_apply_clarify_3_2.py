# -*- coding: utf-8 -*-
"""Разбор ответа раунда 3-2 узла «3» (путь main._apply_gov_clarify)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

KIND = "3"
ROUND = "Раунд 06 — Дело, уточнение (раунд 3-2)"
PAGE = "r06_вопросы_3_2.txt"


def main() -> int:
    import gov_case as pcases
    import gov_modes as gmodes
    import gov_steps as gsteps
    import ogp_stages
    import postanovlenie_prokuror_data as pgov

    S.answer_received("3")
    store = S.store()
    case = store.load("1")
    rnd = S.CHAT / ROUND
    page = S.ensure_page(rnd, PAGE).read_text(encoding="utf-8")
    folder = pcases.node_folder(S.documents_root(), case, KIND,
                                doc_type=gmodes.DECREE_FINAL_TITLE)
    rounds_before = len(ogp_stages.clarify_rounds(case, KIND))
    request = (folder / "Уточнение 3-2.txt").read_text(encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="") or page
    row = case.apply_clarify_answer(KIND, answer_text, raw=page)
    store.save(case)
    name = pcases.clarify_request_name(KIND, rounds_before, S.MODE,
                                       gsteps.plan_size(case))
    (folder / (name[:-4] + " (ИИ-ответ).txt")).write_text(page, encoding="utf-8")
    (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    questions = row.get("questions") or []
    print(f"раунд {row.get('label')}: вопросов {len(questions)}")
    for q in questions:
        print(f"  {q.get('n')}. [{q.get('type')}] {str(q.get('text'))[:70]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
