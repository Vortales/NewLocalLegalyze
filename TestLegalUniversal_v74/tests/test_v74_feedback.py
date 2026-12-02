"""tests/test_v74_feedback.py — выпуск 2.30.0 (`universal-embedded-v74`).

Основание выпуска — решение пользователя по актуальности правовых ссылок
(вопросы из `ВОПРОСЫ_актуальность_законодательной_базы.md`) и его ответы:

* `a_staged` — вариант A внедрять поэтапно: сначала печать документа
  (вводная, обжалование, сроки), затем заявки в чат, затем самопроверка;
* `reestr_json` — снимок базы брать как JSON (52 акта из «Законодательная
  база.7z»), папку пользователь обновляет сам вместе с `Memphis.enc`;
* `both_parts` — в вводной печатать «частями 1 и 2 статьи 36 Конституции»
  (часть 1 — место ОГП в структуре Департамента юстиции, часть 2 — надзор);
* «нумерация на самом деле есть, но она автоматическая, и парсер её не видел;
  возможно ли по порядку и по логике понять, какой это пункт статьи» — да:
  клиент восстанавливает номера пунктов Регламента подачи обращений по
  порядку блоков `list_item` внутри главы;
* `nowhere` — папку `data/law_base/` не коммитить и не класть в архив: её
  кладёт пользователь рядом с клиентом;
* `delete_both` — архивы «Обратная свзять по 68 версии.7z» и «По новым
  документам.7z» из корня удалены.

Что проверяем:

1. снимок базы читается, и ВСЕ ссылки подтверждаются ею;
2. восстановленная нумерация пунктов Регламента — и что номер следует за
   порядком пунктов в базе, а не зашит в коде;
3. без базы печать уходит на запасные строки, и в них нет устаревших номеров
   («статьи 27–28», «статья 16», «ст. 12 Регламента», «ст. 23 Регламента»);
4. документ: вводная, пункт обжалования, сроки, основание отказа, отказ в
   удовлетворении, передача в суд;
5. самопроверка `check_gov_document` называет действующие реквизиты;
6. заявки в чат: памятки этапов, заявка проверки обращения, исходы цепочки,
   форма обращения — и что заявка по-прежнему не читается как ответ ИИ;
7. отметки выпуска 2.30.0 / `universal-embedded-v74` в этой папке.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gov_case                     # noqa: E402  (заявки в чат)
import law_refs                     # noqa: E402  (реквизиты из базы)
import ogp_appeal                   # noqa: E402  (форма обращения)
import ogp_chain                    # noqa: E402  (исходы этапа 1)
import postanovlenie_data as pdata  # noqa: E402  (своя заявка / ответ ИИ)
import postanovlenie_prokuror_data as gdata   # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _base(test) -> law_refs.LawBase:
    """Снимок базы или честный пропуск: папку кладёт пользователь (решение
    `nowhere`), поэтому в чистом клоне её нет и тесты базы пропускаются."""
    base = law_refs.load_base(reload=True)
    if not base:
        test.skipTest("нет снимка базы: папку data/law_base/ кладёт пользователь")
    return base


def _document(doc_type: str, **fields) -> gdata.PostanovlenieProkurora:
    doc = gdata.PostanovlenieProkurora()
    doc.doc_type = doc_type
    doc.author_name = "Jonathan Raine"
    doc.author_rank = "Прокурор"
    doc.author_id = "198632"
    doc.applicant_name = "Arkasha Zelenov"
    doc.appeal_date = "29.11.2026"
    doc.doc_date = "01.12.2026"
    for key, value in fields.items():
        setattr(doc, key, value)
    return doc


#: Номера норм прежней редакции Регламента подачи обращений. Их НЕ ДОЛЖНО быть
#: ни в печати, ни в заявках, ни в запасных строках: в снимке от 30.11.2026
#: Регламент переиздан, и этих статей в нём нет.
STALE_MARKS = ("статьи 27–28", "статьями 27–28",
               "статья 16 Регламента", "статьи 16 Регламента",
               "ст. 16 Регламента", "ст. 12 Регламента",
               "ст. 14 Регламента", "ст. 19 Регламента",
               "ст. 23 Регламента", "ст. 25 Регламента",
               "статьями 11, 12, 13 и 14", "части 4 статьи 6",
               "ст. 5 Регламента", "статьи 18–19")


# --------------------------------------------------------------------------- #
#  1. Снимок базы и полнота ссылок
# --------------------------------------------------------------------------- #

class LawBaseSnapshotTests(unittest.TestCase):
    """База читается, и каждая ссылка подтверждается ею."""

    def test_snapshot_is_read(self):
        base = _base(self)
        self.assertEqual(base.count, 52)
        self.assertTrue(base.parsed_at.startswith("2026-11-30"), base.parsed_at)

    def test_status_describes_the_snapshot(self):
        base = _base(self)
        status = law_refs.base_status(base)
        self.assertEqual(status["acts"], 52)
        self.assertEqual(status["policy"], law_refs.NO_NUMBERING_POINTS)
        self.assertEqual(status["refs"], len(law_refs.LAW_REFS))

    def test_every_ref_is_confirmed_by_the_base(self):
        base = _base(self)
        self.assertEqual(law_refs.missing_refs(base), [])

    def test_every_ref_is_described_and_has_a_fallback(self):
        for key, ref in law_refs.LAW_REFS.items():
            self.assertEqual(ref.key, key, key)
            self.assertGreater(len(ref.meaning), 20, key)
            self.assertTrue(ref.fallback.strip(), key)
            self.assertTrue(ref.render.strip(), key)
            self.assertTrue(ref.act.strip(), key)

    def test_reglament_is_found_by_a_name_fragment(self):
        base = _base(self)
        act = base.find("Регламент подачи обращений")
        self.assertIsNotNone(act)
        self.assertIn("Регламент подачи обращений", act.title)
        self.assertFalse(act.has_articles, "в действующей редакции статей нет")

    def test_gov_law_and_charter_have_articles(self):
        base = _base(self)
        for fragment in ("О деятельности офиса Генерального прокурора",
                         "Устав Офиса Генерального Прокурора",
                         "Конституция штата Сан-Андреас",
                         "Процессуальный кодекс"):
            act = base.find(fragment)
            self.assertIsNotNone(act, fragment)
            self.assertTrue(act.has_articles, fragment)


# --------------------------------------------------------------------------- #
#  2. Восстановленная нумерация пунктов (ответ на вопрос пользователя)
# --------------------------------------------------------------------------- #

class RecoveredNumberingTests(unittest.TestCase):
    """Номер пункта клиент считает по порядку, а не хранит в коде."""

    def test_reglament_has_three_chapters(self):
        base = _base(self)
        points = law_refs.points_map(base)
        self.assertEqual(list(points), ["I", "II", "III"])

    def test_points_are_counted_in_order(self):
        base = _base(self)
        points = law_refs.points_map(base)
        self.assertEqual(len(points["I"]), 4)
        self.assertEqual(len(points["II"]), 6)
        self.assertEqual(len(points["III"]), 7)
        for chapter, items in points.items():
            self.assertEqual([ordinal for ordinal, _text in items],
                             list(range(1, len(items) + 1)), chapter)

    def test_known_norms_kept_their_places(self):
        base = _base(self)
        expected = {
            "deadline_rule_reglament": "пункт 4 главы I",
            "reglament_form": "пункт 2 главы II",
            "reglament_accept": "пункт 4 главы II",
            "reglament_amend": "пункт 5 главы II",
            "reglament_refusal_grounds": "пункт 1 главы III",
            "reglament_refusal_content": "пункт 3 главы III",
            "reglament_stop": "пункт 4 главы III",
            "reglament_final_decision": "пункт 5 главы III",
            "reglament_appeal": "пункт 6 главы III",
        }
        for key, requisit in expected.items():
            value = law_refs.law_ref(key, base)
            self.assertTrue(value.startswith(requisit),
                            f"{key}: {value!r} != {requisit!r}…")
            info = law_refs.explain(key, base)
            self.assertEqual(info["reason"], "resolved_points", key)

    def test_number_follows_the_base_not_the_code(self):
        """Переставили пункты в базе — напечатанный номер поехал за ней."""
        folder = Path(tempfile.mkdtemp()) / "law_base"
        folder.mkdir(parents=True)
        try:
            first = "Отказ должен содержать причину, основание и порядок обжалования."
            second = "Рассмотрение прекращается при отзыве обращения или утрате предмета."
            third = "Решения, действия и бездействие ОГП можно обжаловать уполномоченному прокурору или в суд."
            self._write_act(folder, (first, second, third))
            moved = law_refs.load_base(data_dir=folder.parent, reload=True)
            self.assertEqual(law_refs.law_ref("reglament_appeal", moved),
                             "пункт 3 главы III " + law_refs.REG_GEN_SHORT)
            # тот же акт, но обжалование теперь первое
            self._write_act(folder, (third, first, second))
            moved = law_refs.load_base(data_dir=folder.parent, reload=True)
            self.assertEqual(law_refs.law_ref("reglament_appeal", moved),
                             "пункт 1 главы III " + law_refs.REG_GEN_SHORT)
            self.assertEqual(law_refs.law_ref("reglament_refusal_content", moved),
                             "пункт 2 главы III " + law_refs.REG_GEN_SHORT)
        finally:
            shutil.rmtree(folder.parent, ignore_errors=True)

    def _write_act(self, folder: Path, points: tuple) -> None:
        """Мини-акт в формате снимка: глава III и пункты блоками `list_item`."""
        blocks = [{"type": "paragraph", "text": "Глава III. Отказ и результаты"}]
        blocks += [{"type": "list_item", "text": text} for text in points]
        act = {"format": "ultiparser-topic/1",
               "title": "Регламент подачи обращений в Офис Генерального прокурора",
               "parsed_at": "2026-11-30 13:44:24",
               "posts": [{"n": 1, "author": "Pravik", "date": "13.11.2026",
                          "text": "\n".join(p for p in points),
                          "blocks": blocks}]}
        (folder / "Регламент подачи обращений.json").write_text(
            json.dumps(act, ensure_ascii=False), encoding="utf-8")

    def test_points_are_recovered_from_plain_text_too(self):
        """Если блоков в снимке нет, пункты берутся из строк-маркеров."""
        folder = Path(tempfile.mkdtemp()) / "law_base"
        folder.mkdir(parents=True)
        try:
            text = ("Глава III. Отказ и результаты рассмотрения\n"
                    "- Если законом не установлен отдельный порядок, отказ "
                    "допускается, когда нельзя установить заявителя.\n"
                    "- Отказ должен содержать причину, основание и порядок "
                    "обжалования, а также мотивировку решения.\n"
                    "- Решения, действия и бездействие ОГП можно обжаловать "
                    "уполномоченному прокурору или в суд в установленном порядке.\n")
            act = {"format": "ultiparser-topic/1",
                   "title": "Регламент подачи обращений в Офис Генерального прокурора",
                   "parsed_at": "2026-11-30 13:44:24",
                   "posts": [{"n": 1, "text": text, "blocks": []}]}
            (folder / "Регламент подачи обращений.json").write_text(
                json.dumps(act, ensure_ascii=False), encoding="utf-8")
            base = law_refs.load_base(data_dir=folder.parent, reload=True)
            self.assertEqual(law_refs.law_ref("reglament_appeal", base),
                             "пункт 3 главы III " + law_refs.REG_GEN_SHORT)
        finally:
            shutil.rmtree(folder.parent, ignore_errors=True)

    def test_act_without_points_is_printed_without_a_number(self):
        """Ни статей, ни пунктов — номер не выдумываем (запасная политика)."""
        folder = Path(tempfile.mkdtemp()) / "law_base"
        folder.mkdir(parents=True)
        try:
            act = {"format": "ultiparser-topic/1",
                   "title": "Регламент подачи обращений в Офис Генерального прокурора",
                   "parsed_at": "2026-11-30 13:44:24",
                   "posts": [{"n": 1, "text": "Порядок подачи обращений без "
                                              "разбивки на пункты и статьи.",
                              "blocks": [{"type": "paragraph",
                                          "text": "Порядок подачи обращений."}]}]}
            (folder / "Регламент подачи обращений.json").write_text(
                json.dumps(act, ensure_ascii=False), encoding="utf-8")
            base = law_refs.load_base(data_dir=folder.parent, reload=True)
            value = law_refs.law_ref("reglament_appeal", base)
            self.assertTrue(value, "пустая ссылка недопустима")
            self.assertNotIn("пункт", value)
            self.assertIn("Регламент", value)
        finally:
            shutil.rmtree(folder.parent, ignore_errors=True)


# --------------------------------------------------------------------------- #
#  3. Запасные строки (базы рядом нет)
# --------------------------------------------------------------------------- #

class FallbackTests(unittest.TestCase):
    """Без базы документ остаётся рабочим и не печатает устаревшие номера."""

    def setUp(self):
        self.empty = law_refs.load_base(data_dir=Path(tempfile.mkdtemp()),
                                        reload=True)
        self.assertFalse(self.empty)

    def test_every_ref_prints_something(self):
        for key in law_refs.LAW_REFS:
            self.assertTrue(law_refs.law_ref(key, self.empty).strip(), key)

    def test_no_stale_numbers_in_fallbacks(self):
        for key, ref in law_refs.LAW_REFS.items():
            for mark in STALE_MARKS:
                self.assertNotIn(mark, ref.fallback, f"{key}: {mark}")

    def test_fallback_requisites_match_the_snapshot(self):
        """Запасные строки — те же реквизиты, что подтверждены базой."""
        base = _base(self)
        for key in ("preamble_constitution", "appeal_right",
                    "appeal_deadline_rule", "appeal_procedure_code",
                    "deadline_primary", "deadline_full",
                    "reglament_appeal", "reglament_refusal_grounds"):
            self.assertEqual(law_refs.law_ref(key, self.empty),
                             law_refs.law_ref(key, base), key)

    def test_intake_short_fallback_matches_the_composer(self):
        """Без базы заявка этапа 1 печатает те же реквизиты, что и с ней."""
        base = _base(self)
        composed = law_refs.request_basis("intake_short", base)
        fallback = law_refs.REQUEST_FALLBACK["intake_short"]
        self.assertEqual(composed, fallback)
        info = law_refs.explain("reglament_form", base)
        self.assertEqual(info["reason"], "resolved_points")
        self.assertIn("п. 2 гл. II", composed)
        self.assertIn("п. 4 гл. I", composed)

    def test_request_kinds_are_covered_by_fallbacks(self):
        for kind, composer in law_refs._REQUEST_COMPOSERS.items():
            self.assertIn(kind, law_refs.REQUEST_FALLBACK, kind)
            self.assertTrue(law_refs.REQUEST_FALLBACK[kind].strip(), kind)
            self.assertTrue(law_refs.request_basis(kind, self.empty).strip(),
                            kind)

    def test_request_fallbacks_have_no_stale_numbers(self):
        for kind, text in law_refs.REQUEST_FALLBACK.items():
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{kind}: {mark}")

    def test_preamble_basis_without_base(self):
        lines = law_refs.preamble_basis(self.empty)
        self.assertEqual(len(lines), 3)
        self.assertIn("частями 1 и 2 статьи 36 Конституции", lines[0])
        self.assertIn("частями 1, 2 и 6 статьи 8 Закона", lines[1])
        self.assertIn("главой II Регламента подачи обращений", lines[2])
        self.assertIn("статьёй 10.6 Устава Офиса Генерального Прокурора",
                      lines[2])


# --------------------------------------------------------------------------- #
#  4. Печать документа (этап 1 внедрения)
# --------------------------------------------------------------------------- #

class PreamblePrintTests(unittest.TestCase):
    """Вводная часть: решение пользователя `both_parts` и действующие акты."""

    def setUp(self):
        self.base = law_refs.load_base(reload=True)
        self.doc = _document("О принятии обращения к собственному производству")

    def test_constitution_is_cited_by_both_parts(self):
        text = self.doc.preamble()
        self.assertIn("частями 1 и 2 статьи 36 Конституции штата Сан-Андреас",
                      text)

    def test_gov_law_is_cited_by_parts_one_two_and_six(self):
        self.assertIn("частями 1, 2 и 6 статьи 8 Закона", self.doc.preamble())

    def test_reglament_is_cited_by_chapter_and_charter_by_article(self):
        text = self.doc.preamble()
        self.assertIn("главой II Регламента подачи обращений", text)
        self.assertIn("статьёй 10.6 Устава Офиса Генерального Прокурора", text)

    def test_no_stale_numbers_in_the_preamble(self):
        text = self.doc.preamble()
        for mark in STALE_MARKS:
            self.assertNotIn(mark, text)

    def test_custom_basis_still_wins(self):
        self.doc.preamble_basis = "частью 2 статьи 36 Конституции"
        self.assertIn("частью 2 статьи 36 Конституции", self.doc.preamble())

    def test_preamble_is_confirmed_by_the_base_when_it_is_present(self):
        if not self.base:
            self.skipTest("нет снимка базы")
        for key in ("preamble_constitution", "preamble_gov_law",
                    "preamble_reglament", "preamble_charter"):
            info = law_refs.explain(key, self.base)
            self.assertTrue(info["ok"], f"{key}: {info['reason']}")


class AppealPointPrintTests(unittest.TestCase):
    """Пункт об обжаловании: кому, сроки и порядок — из действующей базы."""

    def setUp(self):
        self.point = _document(
            "О принятии обращения к собственному производству").appeal_point()

    def test_names_whom_to_appeal_to(self):
        self.assertIn("часть 15 статьи 8 Закона", self.point)
        self.assertIn("вышестоящему прокурору либо в суд", self.point)

    def test_names_the_deadline_rule(self):
        self.assertIn("часть 16 той же статьи", self.point)
        self.assertIn("статья 9 Процессуального кодекса штата Сан-Андреас",
                      self.point)

    def test_names_the_reglament_point(self):
        self.assertIn("пункт 6 главы III Регламента подачи обращений",
                      self.point)

    def test_invented_deadline_in_hours_is_gone(self):
        self.assertNotIn("72 часа", self.point)
        self.assertNotIn("не превышающий", self.point)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, self.point)

    def test_refusal_point_does_not_repeat_the_subject(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению")
        points = doc.decision_points()
        appeal = [point for point in points if "обжаловано" in point]
        self.assertEqual(len(appeal), 1, points)
        self.assertEqual(appeal[0].count("Настоящее постановление"), 1,
                         appeal[0])
        self.assertIn("вступает в законную силу с момента подписания и "
                      "публикации и может быть обжаловано", appeal[0])


class DecisionPointsPrintTests(unittest.TestCase):
    """Резолюция: сроки, основания, отказ в удовлетворении, передача в суд."""

    def test_deadline_point_cites_the_charter_and_the_reglament(self):
        doc = _document("О принятии обращения к собственному производству")
        point = [item for item in doc.decision_points()
                 if "рассмотрение обращения в срок" in item][0]
        self.assertIn("не превышающий 72 часов", point)
        self.assertIn("пунктом 2 статьи 10.2 Устава Офиса Генерального "
                      "Прокурора", point)
        self.assertIn("пунктом 4 главы I Регламента подачи обращений", point)

    def test_refusal_grounds_are_taken_from_the_base(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению")
        point = [item for item in doc.decision_points()
                 if item.startswith("Основание отказа")][0]
        self.assertIn("пунктом 1 главы III Регламента подачи обращений", point)
        self.assertIn("пунктом 2 статьи 10.4 Устава Офиса Генерального "
                      "Прокурора", point)

    def test_refusal_in_satisfaction_cites_the_final_decision_point(self):
        doc = _document("Об отказе в удовлетворении обращения")
        point = doc.decision_points()[0]
        self.assertIn("недостаточности представленных доказательств", point)
        self.assertIn("пункт 5 главы III Регламента подачи обращений", point)
        self.assertNotIn("пункт «б» части 1 статьи 23", point)

    def test_court_transfer_cites_the_gov_law(self):
        doc = _document("О передаче материалов обращения в суд")
        point = doc.decision_points()[0]
        self.assertIn("статья 23 Закона «О деятельности офиса Генерального "
                      "прокурора штата San-Andreas»", point)
        self.assertNotIn("пункт «в» части 1 статьи 23", point)

    def test_no_stale_numbers_in_any_resolution(self):
        for doc_type in gdata.GOV_DOC_TYPES:
            doc = _document(doc_type)
            text = " ".join(doc.decision_points())
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{doc_type}: {mark}")


# --------------------------------------------------------------------------- #
#  5. Самопроверка документа (этап 3 внедрения)
# --------------------------------------------------------------------------- #

class CheckDocumentTests(unittest.TestCase):
    """Замечания называют действующие реквизиты, а не устаревшие статьи."""

    def test_deadline_over_the_limit_is_flagged_with_the_charter(self):
        doc = _document("О принятии обращения к собственному производству",
                        points=["Рассмотреть обращение в срок, не превышающий "
                                "120 часов."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("120", issues)
        self.assertIn("пункт 1 статьи 10.2", issues)
        self.assertIn("пункт 2 статьи 10.2", issues)
        self.assertNotIn("ст. 12", issues)

    def test_refusal_without_grounds_is_flagged_with_the_reglament_point(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Настоящее постановление может быть "
                                "обжаловано."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("пунктом 1 главы III Регламента", issues)
        self.assertIn("статьи 10.4 Устава", issues)
        self.assertNotIn("статьи 16", issues)

    def test_reglament_reference_counts_as_a_ground(self):
        """Пункт главы Регламента — достаточная ссылка на норму (v74)."""
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Может быть обжаловано вышестоящему прокурору "
                                "(пункт 6 главы III Регламента подачи "
                                "обращений)."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertNotIn("должно содержать конкретное основание", issues)

    def test_missing_appeal_is_flagged_with_the_current_norms(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("часть 15 статьи 8", issues)
        self.assertIn("статья 9 Процессуального кодекса", issues)
        self.assertIn("пункт 6 главы III Регламента", issues)

    def test_appeal_without_a_norm_is_flagged(self):
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Настоящее постановление может быть обжаловано "
                                "в течение трёх дней."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("без правовой нормы", issues)
        self.assertIn("часть 15 статьи 8", issues)
        self.assertNotIn("27–28", issues)

    def test_norm_marks_accept_the_recovered_numbering(self):
        """«пункт 6 главы III Регламента» — достаточная ссылка на норму."""
        doc = _document("Об отказе в принятии обращения к рассмотрению",
                        points=["Отказать в принятии обращения.",
                                "Настоящее постановление может быть обжаловано "
                                "вышестоящему прокурору (пункт 6 главы III "
                                "Регламента подачи обращений)."])
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertNotIn("без правовой нормы", issues)

    def test_clean_documents_pass(self):
        for doc_type in gdata.GOV_DOC_TYPES:
            doc = _document(doc_type)
            doc.doc_stage = gdata.gov_stage(doc_type)
            if doc.is_final():
                doc.violation_clause = "статья 28 Этического кодекса"
            self.assertEqual(list(gdata.check_gov_document(doc)), [], doc_type)

    def test_final_stage_needs_a_decision_on_the_merits(self):
        doc = _document("О привлечении к административной ответственности",
                        points=["Принять к рассмотрению обращение Arkasha Zelenov."],
                        violation_clause="статья 28 Этического кодекса")
        issues = " ".join(gdata.check_gov_document(doc))
        self.assertIn("итоговое", issues.lower())
        self.assertIn("пункт 5 главы III Регламента", issues)
        self.assertIn("пункт 2 статьи 10.2", issues)


# --------------------------------------------------------------------------- #
#  6. Заявки в чат (этап 2 внедрения)
# --------------------------------------------------------------------------- #

class StageGuideTests(unittest.TestCase):
    """Памятки этапов для ИИ: реквизиты из базы, устаревших номеров нет."""

    def test_primary_guide_is_grounded(self):
        text = gdata.GOV_STAGE_GUIDE[gdata.GOV_STAGE_PRIMARY]
        self.assertTrue(text.startswith("ЭТАП 1 — ПЕРВИЧНОЕ РЕШЕНИЕ"), text[:60])
        for mark in ("ч. 3–5 ст. 8 Закона об ОГП", "ч. 6 ст. 8 Закона об ОГП",
                     "ч. 15–16 ст. 8 Закона об ОГП",
                     "ст. 10.6 Устава ОГП", "п. 1 ст. 10.2 Устава ОГП",
                     "гл. III Регламента"):
            self.assertIn(mark, text, mark)

    def test_final_guide_is_grounded(self):
        text = gdata.GOV_STAGE_GUIDE[gdata.GOV_STAGE_FINAL]
        self.assertTrue(text.startswith("ЭТАП 2 — ИТОГОВОЕ РЕШЕНИЕ"), text[:60])
        for mark in ("п. 2 ст. 10.2 Устава ОГП", "ч. 17 ст. 8 Закона об ОГП",
                     "ст. 9 Закона об ОГП (9.1–9.3)", "ст. 33 Закона об ОГП",
                     "ст. 28 Этического кодекса", "п. 5 гл. III Регламента"):
            self.assertIn(mark, text, mark)

    def test_guides_forbid_invented_numbers(self):
        for stage, text in gdata.GOV_STAGE_GUIDE.items():
            self.assertIn("выдумывать", text, stage)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{stage}: {mark}")

    def test_stage_titles_cite_the_charter_deadlines(self):
        primary = gdata.GOV_STAGE_TITLES[gdata.GOV_STAGE_PRIMARY]
        final = gdata.GOV_STAGE_TITLES[gdata.GOV_STAGE_FINAL]
        self.assertIn("до 24 часов", primary)
        self.assertIn("п. 1 ст. 10.2 Устава ОГП", primary)
        self.assertIn("до 72 часов", final)
        self.assertIn("п. 2 ст. 10.2 Устава ОГП", final)
        for text in (primary, final):
            self.assertNotIn("Регламента", text)

    def test_short_labels_still_fit_the_form(self):
        for stage, label in gdata.GOV_STAGE_SHORT.items():
            self.assertLessEqual(len(label), 46, f"{stage}: {label}")


class IntakeRequestTests(unittest.TestCase):
    """Заявка проверки обращения: нормы из базы и защита от самопрочтения."""

    def setUp(self):
        case = gov_case.GovCase(number="1", appeal_raw="Обращение гражданина.")
        self.text = gov_case.intake_request(case, "Jonathan Raine")

    def test_request_lists_the_current_norms(self):
        self.assertIn("НОРМЫ ДЕЙСТВУЮЩЕЙ БАЗЫ (этап 1)", self.text)
        for mark in ("ч. 3–5 ст. 8 Закона об ОГП", "ч. 6 ст. 8 Закона об ОГП",
                     "п. 2 гл. II Регламента подачи обращений",
                     "п. 4 гл. I Регламента подачи обращений",
                     "ч. 7–8 ст. 8 Закона об ОГП", "ч. 9–12 ст. 8 Закона об ОГП",
                     "ч. 13–14 ст. 8 Закона об ОГП",
                     "ч. 15–16 ст. 8 Закона об ОГП",
                     "п. 1 ст. 10.2 Устава ОГП", "п. 2 ст. 10.2 Устава ОГП",
                     "ст. 9 Процессуального кодекса",
                     "гл. III Регламента подачи обращений"):
            self.assertIn(mark, self.text, mark)

    def test_request_has_no_stale_numbers(self):
        for mark in STALE_MARKS:
            self.assertNotIn(mark, self.text, mark)

    def test_request_is_still_recognised_as_our_own(self):
        self.assertTrue(pdata.is_own_request(self.text))

    def test_request_is_not_parsed_as_an_answer(self):
        self.assertFalse(gdata.parse_intake_answer(self.text)["ok"])
        self.assertFalse(gdata.has_intake_block(self.text))

    def test_request_fits_the_length_limit(self):
        limit = pdata._INTAKE_REQUEST_LIMIT
        self.assertLessEqual(len(self.text), limit,
                             f"заявка {len(self.text)} > лимита {limit}")
        self.assertEqual(limit, 6000)

    def test_answer_with_a_state_line_is_not_our_request(self):
        """Защита v74: длинный текст со строкой состояния — это ответ ИИ."""
        answer = self.text + "\n===ПРОВЕРКА ОБРАЩЕНИЯ===\nСостояние: Отказано\n"
        self.assertFalse(pdata.is_own_request(answer))

    def test_norm_block_is_one_line_with_a_menu_marker(self):
        lines = [line for line in self.text.splitlines()
                 if line.startswith("НОРМЫ ДЕЙСТВУЮЩЕЙ БАЗЫ")]
        self.assertEqual(len(lines), 1)
        self.assertTrue(gdata._is_state_menu(lines[0]),
                        "строку должен отсекать фильтр описаний формата")


class ChainAndFormRequestTests(unittest.TestCase):
    """Исходы цепочки и форма обращения — тоже из действующей базы."""

    def test_every_outcome_has_a_basis_kind(self):
        for outcome, data in ogp_chain.OUTCOMES.items():
            self.assertIn("basis_kind", data, outcome)
            self.assertIn(data["basis_kind"], law_refs._REQUEST_COMPOSERS,
                          outcome)
            self.assertTrue(ogp_chain.outcome_basis(outcome).strip(), outcome)

    def test_outcome_bases_are_grounded(self):
        expected = {
            ogp_chain.OUTCOME_ACCEPT: "ч. 6 п. «а» ст. 8 Закона об ОГП",
            ogp_chain.OUTCOME_REFUSE: "ч. 7–8 ст. 8 Закона об ОГП",
            ogp_chain.OUTCOME_REDIRECT: "ч. 9–12 ст. 8 Закона об ОГП",
            ogp_chain.OUTCOME_STOP: "ч. 13–14 ст. 8 Закона об ОГП",
        }
        for outcome, requisit in expected.items():
            self.assertIn(requisit, ogp_chain.outcome_basis(outcome), outcome)

    def test_outcome_bases_have_no_stale_numbers(self):
        for outcome in ogp_chain.OUTCOME_ORDER:
            text = ogp_chain.outcome_basis(outcome)
            for mark in STALE_MARKS:
                self.assertNotIn(mark, text, f"{outcome}: {mark}")

    def test_unknown_outcome_gives_an_empty_basis(self):
        self.assertEqual(ogp_chain.outcome_basis("нет такого исхода"), "")

    def test_appeal_form_header_is_grounded(self):
        header = ogp_appeal._HEADER
        self.assertIn("ч. 3–5 ст. 8 Закона об ОГП", header)
        self.assertIn("п. 2 гл. II Регламента подачи обращений", header)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, header, mark)

    def test_stage_one_hint_has_no_stale_article(self):
        import ogp_stages
        hint = ogp_stages.STAGE1_HINTS[ogp_stages.STATE_REFUSE]
        self.assertIn("Закону об ОГП", hint)
        for mark in STALE_MARKS:
            self.assertNotIn(mark, hint, mark)


# --------------------------------------------------------------------------- #
#  7. Папка базы: решение пользователя `nowhere`
# --------------------------------------------------------------------------- #

class LawBaseFolderTests(unittest.TestCase):
    """Снимок базы кладёт пользователь: в git и в архиве версии его нет."""

    def test_snapshot_folder_is_ignored_by_git(self):
        ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("data/law_base/", ignore)

    def test_readme_explains_where_the_snapshot_lives(self):
        readme = _src("README.md")
        self.assertIn("data/law_base/", readme)
        self.assertIn("Memphis.enc", readme)
        self.assertIn("рядом с exe", readme)
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v74.md").read_text(encoding="utf-8")
        self.assertIn("data_roots", notes)
        self.assertIn("%APPDATA%", notes)

    def test_archive_does_not_carry_the_snapshot(self):
        archive = ROOT / "TestLegalUniversal_v74_полная_версия.tar.gz"
        if not archive.is_file():
            self.skipTest("архив версии ещё не собран")
        import tarfile
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertFalse(any("law_base" in name for name in names),
                         "снимок базы не должен попадать в архив")

    def test_module_does_not_read_the_encrypted_file(self):
        """Клиент не расшифровывает `Memphis.enc` — только JSON-снимок.

        Проверяем код (ast), а не текст докстринга: упоминание имени файла в
        комментарии не делает клиента расшифровщиком.
        """
        import ast
        tree = ast.parse(_src("law_refs.py"))
        names = {node.id for node in ast.walk(tree)
                 if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree)
                  if isinstance(node, ast.Attribute)}
        for banned in ("decrypt", "decrypt_file", "read_enc", "load_enc"):
            self.assertNotIn(banned, names, banned)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                self.assertFalse(node.value.endswith(".enc"), node.value)
        imports = {alias.name for node in ast.walk(tree)
                   if isinstance(node, (ast.Import, ast.ImportFrom))
                   for alias in node.names}
        self.assertNotIn("py7zr", imports)
        self.assertNotIn("crypto_utils", imports)
        self.assertIn('LAW_BASE_DIRS = ("law_base", "reestr")',
                      _src("law_refs.py"))


# --------------------------------------------------------------------------- #
#  7.1. Где клиент ищет снимок: рядом с exe, а не только внутри сборки
# --------------------------------------------------------------------------- #

class SnapshotLocationTests(unittest.TestCase):
    """Папку базы пользователь кладёт рядом с программой — клиент обязан её
    найти и в исходниках, и в собранном exe (порядок корней как в
    `main._program_dir()`, v35)."""

    ACT = "Регламент подачи обращений"

    def _snapshot(self, folder: Path, points: int = 3) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        texts = ["Если законом не установлен отдельный порядок, отказ "
                 "допускается, когда нельзя установить заявителя.",
                 "Отказ должен содержать причину, основание и порядок "
                 "обжалования, а также мотивировку решения.",
                 "Решения, действия и бездействие ОГП можно обжаловать "
                 "уполномоченному прокурору или в суд."]
        blocks = [{"type": "paragraph", "text": "Глава III. Отказ и результаты"}]
        blocks += [{"type": "list_item", "text": text}
                   for text in texts[:points]]
        act = {"format": "ultiparser-topic/1",
               "title": self.ACT + " в Офис Генерального прокурора",
               "parsed_at": "2026-11-30 13:44:24",
               "posts": [{"n": 1, "text": " ".join(texts[:points]),
                          "blocks": blocks}]}
        (folder / (self.ACT + ".json")).write_text(
            json.dumps(act, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        # кэш снимка возвращаем на настоящий: тесты не должны оставлять за
        # собой временную базу
        self.addCleanup(law_refs.load_base, reload=True)

    def test_module_folder_and_app_dir_are_roots(self):
        import config
        roots = [Path(root) for root in law_refs.data_roots()]
        self.assertIn(Path(law_refs.__file__).resolve().parent, roots)
        self.assertEqual(roots[-1], Path(config.APP_DIR))

    def test_exe_folder_is_the_first_root_when_compiled(self):
        program = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable",
                                      str(program / "Legalyze.exe")):
                roots = [Path(root) for root in law_refs.data_roots()]
            self.assertEqual(roots[0], program)
        finally:
            shutil.rmtree(program, ignore_errors=True)

    def test_snapshot_next_to_the_exe_is_used(self):
        """Снимок рядом с exe выигрывает у копии внутри сборки."""
        program = Path(tempfile.mkdtemp())
        bundle = Path(tempfile.mkdtemp())
        try:
            self._snapshot(program / "data" / "law_base", points=3)
            self._snapshot(bundle / "data" / "law_base", points=2)
            found, paths, searched = law_refs.find_law_folder(
                roots=(program, bundle))
            self.assertEqual(found, program / "data" / "law_base")
            self.assertEqual(len(paths), 1)
            self.assertEqual(searched[0],
                             str(program / "data" / "law_base"))
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable",
                                      str(program / "Legalyze.exe")), \
                    mock.patch("config.RESOURCE_DIR", bundle):
                base = law_refs.load_base(reload=True)
                self.assertEqual(base.count, 1)
                self.assertEqual(Path(base.folder).parent.parent, program)
                # три пункта в главе → обжалование это пункт 3
                self.assertTrue(
                    law_refs.law_ref("reglament_appeal", base)
                    .startswith("пункт 3 главы III"),
                    law_refs.law_ref("reglament_appeal", base))
        finally:
            shutil.rmtree(program, ignore_errors=True)
            shutil.rmtree(bundle, ignore_errors=True)

    def test_reestr_is_used_when_law_base_is_absent(self):
        program = Path(tempfile.mkdtemp())
        try:
            self._snapshot(program / "data" / "reestr", points=2)
            found, paths, searched = law_refs.find_law_folder(roots=(program,))
            self.assertEqual(found, program / "data" / "reestr")
            self.assertEqual(len(paths), 1)
            self.assertEqual(len(searched), 2, searched)
        finally:
            shutil.rmtree(program, ignore_errors=True)

    def test_missing_snapshot_reports_where_it_looked(self):
        empty = Path(tempfile.mkdtemp())
        try:
            found, paths, searched = law_refs.find_law_folder(roots=(empty,))
            self.assertIsNone(found)
            self.assertEqual(paths, [])
            self.assertEqual(searched, (str(empty / "data" / "law_base"),
                                        str(empty / "data" / "reestr")))
            base = law_refs.load_base(data_dir=empty, reload=True)
            self.assertFalse(base)
            status = law_refs.base_status(base)
            self.assertFalse(status["found"])
            self.assertEqual(len(status["searched"]), 2)
            # печать при этом не ломается — запасные строки
            self.assertTrue(law_refs.law_ref("appeal_right", base))
        finally:
            shutil.rmtree(empty, ignore_errors=True)
            self.addCleanup(law_refs.load_base, data_dir=None, reload=True)


# --------------------------------------------------------------------------- #
#  8. Отметки выпуска в ЭТОЙ папке: 2.30.0 / `universal-embedded-v74`
# --------------------------------------------------------------------------- #

class ReleaseV74Tests(unittest.TestCase):
    """Папка несёт выпуск 2.30.0; прежние выпуски не тронуты."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.30.0"', _src("config.py"))
        self.assertIn("universal-embedded-v74", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v74"',
                      _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.30.0.0"', script)
        self.assertIn('"--product-version=2.30.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.30.0.0", build)
        self.assertIn("TestLegalUniversal_v74", build)

    def test_readme_documents_v74_first(self):
        readme = _src("README.md")
        self.assertIn("**v74**", readme)
        self.assertLess(readme.index("**v74**"), readme.index("**v73**"))
        self.assertIn("law_refs", readme)
        self.assertIn("Законодательная база.7z", readme)
        self.assertIn("TestLegalUniversal_v74_полная_версия.tar.gz", readme)

    def test_changelog_describes_the_release(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v74.md").read_text(encoding="utf-8")
        for mark in ("2.30.0", "law_refs", "data/law_base", "data_roots", "Законодательная "
                     "база.7z", "пункт 6 главы III", "статьи 10.2 Устава",
                     "частями 1 и 2 статьи 36", "Ran 1767"):
            self.assertIn(mark, notes, mark)

    def test_previous_release_notes_are_untouched(self):
        old = (ROOT / "ИСПРАВЛЕНИЯ_v73.md").read_text(encoding="utf-8")
        self.assertIn("2.29.0", old)
        self.assertIn("TestLegalUniversal_v73/", old)

    def test_prompt_is_untouched(self):
        prompts = REPO / "Для новой версии" / "Текущий промт"
        self.assertIn("promt 1.44.txt", _src("README.md"))
        text = (prompts / "promt 1.44.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.44.", text)

    def test_reestr_folder_still_holds_one_act(self):
        """`data/reestr/` не тронута: её читает `default_regulation_path`."""
        folder = ROOT / "data" / "reestr"
        self.assertTrue(folder.is_dir())
        self.assertEqual(len(list(folder.glob("*.json"))), 1)


if __name__ == "__main__":
    unittest.main()
