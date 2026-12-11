# -*- coding: utf-8 -*-
"""Разбор ответа раунда 2 узла «Описание ситуации»: цепочки постановлений.

Тот же путь клиента (`main._apply_gov_gap`): очистка ответа, разбор вопросов и
цепочек, запись в дело, «Проверка ситуации.txt», строка состояния.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

ROUND = "Раунд 02 — Описание ситуации, цепочки постановлений"


def main() -> int:
    import gov_case as cases
    import gov_steps as gsteps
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
    page = S.ensure_page(rnd, "r02_цепочки.txt").read_text(encoding="utf-8")
    request = (folder / "Проверка ситуации (цепочки, заявка).txt").read_text(
        encoding="utf-8")

    answer_text = pgov.extract_ai_answer(page, request, want="intake") or page
    questions = ogp_chain.parse_questions(answer_text)
    chains = ogp_stages.split_chains(answer_text)
    print(f"очищенный ответ: {len(answer_text)} знаков")
    print(f"вопросов: {len(questions)}; цепочек разобрано: {len(chains)}")
    for chain in chains:
        print(f"  {chain.get('letter')}) {chain.get('title')} — шагов "
              f"{len(chain.get('steps') or [])}")
        for step in chain.get("steps") or []:
            print(f"     {step.get('n')}. {step.get('title')} "
                  f"[{step.get('kind')}] деят.: {step.get('activity')}")

    if not questions and not chains:
        (folder / "Проверка ситуации (не разобрана).txt").write_text(
            page.replace("\r\n", "\n"), encoding="utf-8")
        print("ОТВЕТ НЕ РАЗОБРАН — «Проверка ситуации (не разобрана).txt»")
        return 1

    case.set_work_node(
        "1", input=str(case.appeal_raw or ""),
        answer=str(answer_text or page), done=bool(chains),
        when=datetime.now().strftime("%d.%m.%Y %H:%M"))
    if questions and not chains:
        case.apply_clarify_answer("1", answer_text, raw=page)
    if chains:
        added = case.apply_chains(chains)
        print("применено цепочек:", added)
    # Прокурор в окне «Цепочка шагов» сразу выбирает вариант A: адаптивный
    # вариант засеян мусорной цепочкой раунда 1 (расхождение Р1), и папки узлов
    # клиент строит по активной цепочке — работать в Z нельзя.
    if str(case.work_letter or "") != "A":
        print("выбор варианта цепочки:", case.work_letter, "-> A")
        case.use_chain("A")
    store.save(case)
    (folder / "Проверка ситуации.txt").write_text(
        page.replace("\r\n", "\n"), encoding="utf-8")

    step = int(case.next_work_step() or 0)
    kind = f"2.{step}" if step else ""
    shown = (gsteps.caption_by_case(case, kind) if kind else gsteps.caption_of(1))
    print("статус: цепочка получена —", shown,
          "| активный вариант:", case.work_letter,
          "| шагов в нём:", len(case.work_plan or []))
    for chain in case.work_chains or []:
        print(f"  дело: {chain.get('letter')}) {chain.get('title')} — "
              f"{len(chain.get('steps') or [])} шагов")
        for st in chain.get("steps") or []:
            print(f"     {st.get('n')}. {str(st.get('title'))[:70]}")

    (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    S.dump("04_после_раунда2", {
        "дело": case.number,
        "активный_вариант": case.work_letter,
        "план": case.work_plan,
        "цепочки": case.work_chains,
        "следующий_шаг": step,
        "номер_постановления_2.1": case.doc_number_for("2.1"),
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
