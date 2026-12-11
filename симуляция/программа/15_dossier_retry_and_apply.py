# -*- coding: utf-8 -*-
"""Повторная заявка «Дела» (автоповтор клиента) и разбор второго ответа.

Повторяет `psend.rearm` + перезапуск отправки из `_gov_dossier_retry`: та же
заявка уходит вторым сообщением в чат; второй ответ ИИ разбирается путём
`_apply_gov_dossier` (HTML, файлы папки, замечания).
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

ROUND = "Раунд 09 — Дело (итоговое), повторная заявка"
PAGE = "r08b_дело_повтор.txt"
PROSECUTOR = "Marcus Nomad"


def main() -> int:
    import gov_case as pcases
    import doc_layout as dl
    import dossier
    import ai_request
    import pending_send as psend
    import instructions as instr
    import postanovlenie_prokuror_data as pgov

    store = S.store()
    case = store.load("1")
    if str((case.dossier or {}).get("html") or ""):
        print("дело уже собрано:", (case.dossier or {}).get("html"))
        return 0
    root = S.documents_root()
    dfolder = dl.case_dir(root, case.number, getattr(case, "doc_base", ""),
                          mode=S.MODE) / "Дело — итог"

    # 1. Повторная отправка той же заявки (rearm записи отложенной отправки).
    record = psend.load(root) or {}
    print("запись очереди на повтор:", "найдена (rearm)" if record
          else "не найдена — пересборка")
    if not record:
        request_path = dfolder / "Заявка (итоговое дело).txt"
        appeal_path = ai_request.write_appeal_file(
            dfolder, str(case.appeal_raw or ""), mode=S.MODE)
        record = psend.build_record(
            kind="dossier",
            request_text=request_path.read_text(encoding="utf-8"),
            message_text=ai_request.document_message(
                request_path.name, appeal_path.name, mode=S.MODE),
            appeal_path=str(appeal_path), appeal_text=str(case.appeal_raw or ""),
            source_path=str(request_path), case_number=str(case.number),
            stage_kind=pcases.STAGE_MEASURE,
            stage_index=case.stage_number(pcases.STAGE_MEASURE),
            doc_type="Дело по постановлению", document_kind="gov", mode=S.MODE,
            section=instr.SECTION_GOVERNMENT, node_kind="3",
            title=f"Дело · Ситуация №{case.number}")
    record = psend.rearm(record)
    meta = S.restart_pending(record)
    print("очередь:", meta["режим_очереди"], meta["заголовок"],
          "| перезапусков:", meta["перезапусков"])
    rnd = S.round_dir(ROUND)
    S.save_message(rnd, record.get("message_text") or "")
    S.attach(rnd, [S.PROMPT_PDF, S.template_file(),
                   Path(record.get("appeal_path") or ""),
                   Path(record.get("source_path") or "")])
    S.attach_instructions(rnd, instr.SECTION_GOVERNMENT)

    # 2. Второй ответ ИИ — разбор и печать дела.
    S.answer_received("3")
    page = S.ensure_page(rnd, PAGE).read_text(encoding="utf-8")
    request = (dfolder / "Заявка (итоговое дело).txt").read_text(encoding="utf-8")
    answer_text = pgov.extract_ai_answer(page, request, want="") or page
    fields = dossier.parse_dossier(answer_text)
    if not fields:
        print("ВТОРОЙ ОТВЕТ ТОЖЕ БЕЗ БЛОКА — дело не собрано")
        return 1
    # Эхо-фильтр заявки выбрасывает строку «Номер делопроизводства: …»
    # (`_is_request_echo_line` не знает ключей разделов дела — расхождение Р7),
    # а `set_dossier(**SECTION_KEYS)` затирает зарезервированный номер пустым
    # значением (расхождение Р5). Номер берётся тем же способом, каким его
    # назначил клиент перед заявкой: реестр `reserve_dossier_number_for`
    # возвращает тот же зарезервированный DJA-номер.
    if not str(fields.get("number") or "").strip():
        fields["number"] = pcases.reserve_dossier_number_for(
            store, case, "3", PROSECUTOR)
        print("номер восстановлен из реестра:", fields["number"])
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
    S.dump("15_после_дела", {"номер": fields.get("number"), "замечания": notes,
                             "html": str(html_path),
                             "повторов": (case.dossier or {}).get("retry")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
