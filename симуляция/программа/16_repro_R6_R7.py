# -*- coding: utf-8 -*-
"""Минимальные воспроизведения расхождений Р6 и Р7 (см. `симуляция/ОТЧЁТ.md`).

Оба воспроизведения работают на кодей выпуска v91 и НЕ трогают дело симуляции:
ничего не создаётся и не перезаписывается, только печать.

Р6 — `_ANSWER_ANCHORS` не знает блок `===ДЕЛО===`, зато альтернатива
     `ПОСТАНОВЛЕНИЕ\\s*(?:№.*)?` с жадным `.*` ловит строку материала
     «Постановление № 0001-1 …» в разделе VI: голова ответа обрезается ПОСЛЕ
     раздела VI и блок дела теряется целиком.
Р7 — эхо-фильтр `_is_request_echo_line` выбрасывает строку
     «Номер делопроизводства: …», потому что «поле документа» он узнаёт через
     `_normalize_gov_key`, а ключи разделов дела (`dossier.SECTION_KEYS`)
     тому неизвестны. Воспроизводится на пинах самого выпуска:
     `tests/samples_v91/ответ_дело.txt` + `заявка_дело.txt`.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim_lib as S  # noqa: E402

MINI_PAGE = """===ДЕЛО===
Номер делопроизводства: DJA-11122026MN-01
Дело направляется в: Офис Генерального прокурора штата Сан-Андреас
I. ВВОДНАЯ ЧАСТЬ:
Текст вводной части.
VI. МАТЕРИАЛЫ ДЕЛА:
Постановление № 0001-1 от 11.12.2026 — основной документ дела
===КОНЕЦ ДЕЛА===
===КОНЕЦ ОТВЕТА===
"""


def repro_r6() -> None:
    import postanovlenie_prokuror_data as pgov
    import dossier

    print("=== Р6: строка материала «Постановление № …» работает якорем ответа")
    cleaned = pgov.extract_ai_answer(MINI_PAGE, "", want="")
    print("  страница:", len(MINI_PAGE), "знаков -> очищено:", len(cleaned))
    print("  осталось строк:", len([x for x in cleaned.splitlines() if x.strip()]))
    for line in cleaned.splitlines()[:3]:
        print("   ", repr(line[:70]))
    print("  parse_dossier(очищено) полей:",
          len([v for v in dossier.parse_dossier(cleaned).values() if v]))
    print("  parse_dossier(страница) полей:",
          len([v for v in dossier.parse_dossier(MINI_PAGE).values() if v]))
    region = pgov._pick_answer_region(MINI_PAGE.replace("\r\n", "\n"), "")
    for rx in pgov._ANSWER_ANCHORS:
        match = rx.search(region)
        if match:
            print("  якорь сработал на:", repr(region[match.start():match.start() + 60]))
    print("  якоря дела в _ANSWER_ANCHORS нет:",
          "ДЕЛО" not in pgov._ANCHOR_LINE.pattern)


def repro_r7() -> None:
    import postanovlenie_prokuror_data as pgov
    import dossier

    print("=== Р7: эхо-фильтр съедает «Номер делопроизводства» (пины v91)")
    samples = S.PROGRAM / "tests" / "samples_v91"
    page = (samples / "ответ_дело.txt").read_text(encoding="utf-8")
    request = (samples / "заявка_дело.txt").read_text(encoding="utf-8")
    cleaned = pgov.extract_ai_answer(page, request, want="")
    fields_raw = dossier.parse_dossier(page)
    fields_clean = dossier.parse_dossier(cleaned)
    print("  образец страницы:", len(page), "| образец заявки:", len(request))
    print("  очищено:", len(cleaned))
    print("  parse_dossier(страница): полей", len([v for v in fields_raw.values() if v]),
          "| номер", repr(fields_raw.get("number")))
    print("  parse_dossier(очищено): полей", len([v for v in fields_clean.values() if v]),
          "| номер", repr(fields_clean.get("number")))
    dropped = [line.strip() for line in
               cleaned_and_dropped(page, request) if line.strip()]
    print("  выброшено эхо-фильтром:", dropped)
    for key in ("Номер делопроизводства", "Дело направляется в", "Дата дела",
                "Обвиняемые", "Разработал"):
        print(f"  _normalize_gov_key({key!r}) =", repr(pgov._normalize_gov_key(key)))
    probe = "Номер делопроизводства: DJA-11122026MN-01"
    echo = pgov._request_echo(request)
    print("  строка", repr(probe))
    print("    в эхо-множестве заявки:", pgov._norm_line(probe) in echo,
          "| считается полем документа:",
          bool(pgov._normalize_gov_key(probe.split(":", 1)[0])),
          "| выбрасывается как эхо:", pgov._is_request_echo_line(probe, echo))


def cleaned_and_dropped(page: str, request: str) -> list:
    """Строки ответа, которые эхо-фильтр выбросил как цитату заявки."""
    import postanovlenie_prokuror_data as pgov

    raw = page.replace("\r\n", "\n").replace("\r", "\n")
    region = pgov._pick_answer_region(raw, "")
    start = None
    for rx in pgov._ANSWER_ANCHORS:
        match = rx.search(region)
        if match and (start is None or match.start() < start):
            start = match.start()
    body = region[start:] if start is not None else region
    end = pgov._ANSWER_END.search(body)
    if end is not None:
        body = body[:end.end()]
    echo = pgov._request_echo(request)
    return [line.strip() for line in body.splitlines()
            if line.strip() and not pgov._is_page_junk(line.strip())
            and pgov._is_request_echo_line(line.strip(), echo)]


def main() -> int:
    repro_r6()
    print()
    repro_r7()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
