# -*- coding: utf-8 -*-
"""Разбор ответа раунда 1 узла «Описание ситуации» (путь main._apply_gov_gap).

Читает «Страница чата.txt» раунда, очищает ответ (`pgov.extract_ai_answer`),
разбирает вопросы (`ogp_chain.parse_questions`) и цепочки
(`ogp_stages.split_chains`), пишет в дело и сохраняет «Проверка ситуации.txt».
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

ROUND = "Раунд 01 — Описание ситуации, проверка полноты"


def main() -> int:
    import gov_case as cases
    import gov_modes as modes
    import ogp_chain
    import ogp_stages
    import postanovlenie_prokuror_data as pgov

    store = S.store()
    case = store.load("1")
    folder = store.folder(case.number)
    rnd = S.CHAT / ROUND
    sent = S.answer_received("1")
    if sent:
        print("заявка ушла в чат:", sent)
    page = S.ensure_page(rnd, "r01_вопросы_1_2.txt").read_text(encoding="utf-8")
    request = (folder / "Проверка ситуации (заявка).txt").read_text(encoding="utf-8")

    answer_text = pgov.extract_ai_answer(page, request, want="intake") or page
    questions = ogp_chain.parse_questions(answer_text)
    chains = ogp_stages.split_chains(answer_text)
    print(f"очищенный ответ: {len(answer_text)} знаков")
    print(f"вопросов разобрано: {len(questions)}; цепочек: {len(chains)}")
    for q in questions:
        print(f"  {q.get('n')}. [{q.get('type')}] "
              f"{str(q.get('text'))[:70]}… вариантов: {len(q.get('options') or [])}")

    if not questions and not chains:
        (folder / "Проверка ситуации (не разобрана).txt").write_text(
            page.replace("\r\n", "\n"), encoding="utf-8")
        print("ОТВЕТ НЕ РАЗОБРАН — файл «Проверка ситуации (не разобрана).txt»")
        return 1

    case.set_work_node(
        "1", input=str(case.appeal_raw or ""),
        answer=str(answer_text or page), done=bool(chains),
        when=datetime.now().strftime("%d.%m.%Y %H:%M"))
    if questions and not chains:
        row = case.apply_clarify_answer("1", answer_text, raw=page)
        print("раунд уточнения:", row.get("label"), "вопросов:",
              len(row.get("questions") or []))
    if chains:
        case.apply_chains(chains)
    store.save(case)
    (folder / "Проверка ситуации.txt").write_text(
        page.replace("\r\n", "\n"), encoding="utf-8")

    # Строка состояния, которую показывает клиент.
    if chains:
        step = int(case.next_work_step() or 0)
        kind = f"2.{step}" if step else ""
        import gov_steps as gsteps
        shown = (gsteps.caption_by_case(case, kind) if kind
                 else gsteps.caption_of(1))
        print("статус: цепочка получена —", shown)
    else:
        print("статус: открыто окно «Уточнение» —", modes.text(
            case.case_mode(), "tab_case"))
    (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    S.dump("02_после_раунда1", {
        "дело": case.number,
        "узел_1": case.work_node("1"),
        "цепочки": case.work_chains,
        "вопросов": len(questions),
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
