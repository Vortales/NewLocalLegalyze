# -*- coding: utf-8 -*-
"""Разбор ответа «Дела»: HTML-страница дела, файлы папки (main._apply_gov_dossier)."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

KIND = "3"
ROUND = "Раунд 08 — Дело (итоговое), заявка и ответ"
PAGE = "r08_дело.txt"


def main() -> int:
    import gov_case as pcases
    import doc_layout as dl
    import dossier
    import postanovlenie_prokuror_data as pgov

    store = S.store()
    case = store.load("1")
    rnd = S.CHAT / ROUND
    page = S.ensure_page(rnd, PAGE).read_text(encoding="utf-8")
    dfolder = dl.case_dir(S.documents_root(), case.number,
                          getattr(case, "doc_base", ""), mode=S.MODE) / "Дело — итог"
    request = (dfolder / "Заявка (итоговое дело).txt").read_text(encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="") or page
    fields = dossier.parse_dossier(answer_text)
    if not fields:
        # Путь клиента (main._gov_dossier_retry): ответ без блока — файл
        # «Дело (ИИ-ответ без блока).txt», счётчик повтора и повторная заявка.
        (dfolder / "Дело (ИИ-ответ без блока).txt").write_text(page,
                                                              encoding="utf-8")
        case.set_dossier(retry=int((case.dossier or {}).get("retry") or 0) + 1)
        store.save(case)
        (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
        print("БЛОК ДЕЛА НЕ РАЗОБРАН очисткой ответа — автоповтор заявки 1 из 1")
        print("очищенный текст:", len(answer_text), "знаков из", len(page),
              "(блок дела срезан якорем ответа: ОТЧЁТ, расхождение Р6)")
        print("слот очереди НЕ освобождён — запись уходит в повтор (rearm)")
        return 2
    # Ответ получен и разобран — слот отложенной отправки освобождается,
    # как это делает клиент (main._pending_answer_received → psend.clear).
    S.answer_received("3")
    restored = dossier.restore_material_links(fields, case)
    html_path = dfolder / f"{fields.get('number') or case.number}.html"
    html_mode = str(getattr(case, "mode", "") or "") or S.MODE
    html_path.write_text(dossier.dossier_html(fields, case.number, html_mode),
                         encoding="utf-8")
    (dfolder / "Дело (ИИ-ответ).txt").write_text(page, encoding="utf-8")
    (dfolder / "Дело (заявка).txt").write_text(
        str((case.dossier or {}).get("request") or ""), encoding="utf-8")
    notes = dossier.check_dossier(fields, case)
    if notes:
        (dfolder / "Проверка дела.txt").write_text(
            "\n".join(f"• {note}" for note in notes), encoding="utf-8")
    case.set_dossier(answer=page, png="", html=str(html_path),
                     folder=str(dfolder),
                     when=datetime.now().strftime("%d.%m.%Y %H:%M"),
                     stale=False,
                     **{key: fields.get(key, "")
                        for key in dossier.SECTION_KEYS})
    case.add_dossier_history({"number": fields.get("number", ""),
                              "when": datetime.now().strftime("%d.%m.%Y %H:%M"),
                              "png": "", "html": str(html_path)})
    store.save(case)
    (rnd / "Ответ ИИ.txt").write_text(answer_text, encoding="utf-8")
    print("номер дела:", fields.get("number"))
    print("направляется в:", fields.get("directed"))
    print("восстановлено ссылок:", restored)
    print("замечаний проверки:", len(notes))
    for note in notes:
        print("   -", note)
    print("HTML:", html_path.name, html_path.stat().st_size, "байт")
    S.dump("14_после_дела", {"номер": fields.get("number"),
                             "замечания": notes, "html": str(html_path),
                             "разделы": {k: len(str(v)) for k, v in fields.items()}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
