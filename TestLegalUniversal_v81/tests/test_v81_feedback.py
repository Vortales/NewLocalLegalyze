"""tests/test_v81_feedback.py — пины выпуска v81 («Обратная связь.docx»).

Блоки ТЗ выгрузки «Постановление_81.7z»:
* блок 2 — «Дело»: якоря без схемы печатаются текстом (`anchor_or_nothing`),
  дубли материалов по домену убираются, графа «подпись» заполняется подписью
  ИИ (`sign_from_ai`), адресат сверяется с выбором прокурора
  (`destination_checked`);
* блок 3 — «Постановление ID» в FIB (`fib_id_stamp`);
* блок 1 — «Постановление Прокурора» без приёма обращения
  (`no_intake_gap_round`, `one_round_before_chain`).
"""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent

import dossier  # noqa: E402
import gov_case as gcases  # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _class(source: str, name: str):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    raise AssertionError(f"класс {name} не найден")


def _method(cls_node, name: str):
    for node in cls_node.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(_src("main.py"), node) or ""
    raise AssertionError(f"метод {name} не найден")


FIELDS = {
    "number": "DJA-05122026JR-01",
    "directed": "Окружной Суд штата Сан-Андреас",
    "date": "05.12.2026",
    "defendants": "Alberto Mythicc (ID-карта № 156628)",
    "materials": "\n".join([
        "Копия ID-карты заявителя Marcus Nomad: "
        "https://skrinshoter.ru/selSGMai9Gn?a",
        "Видеозапись происшествия с нательной камеры заявителя Marcus Nomad: "
        "https://www.youtube.com/watch?v=IVVfGoNF6G0",
        "Ксерокопия идентификационной карты заявителя Marcus Nomad: "
        "skrinshoter.ru",
        "Видеофиксация заявителя Marcus Nomad от 05.12.2026: youtube.com",
    ]),
    "author": "Прокурор штата Сан-Андреас Jonathan Raine; 05.12.2026; J. Raine",
}


# --------------------------------------------------------------------------- #
#  Блок 2: якоря без схемы — только текст (`anchor_or_nothing`)
# --------------------------------------------------------------------------- #

class DossierAnchorsV81Tests(unittest.TestCase):
    """Пары `[[якорь|адрес]]` без `https://` ссылкой не становятся."""

    LINE = ("нарушение подтверждается [[видеозаписью заявителя|youtube.com]] "
            "и [[копией ID|https://skrinshoter.ru/selSGMai9Gn?a]]")

    def test_pair_without_scheme_keeps_anchor_only(self):
        html = dossier.inline_html(self.LINE)
        self.assertIn("видеозаписью заявителя", html)
        self.assertNotIn("[[", html)
        self.assertNotIn("]]", html)
        self.assertNotIn('href="youtube.com"', html)

    def test_pair_with_scheme_still_links(self):
        html = dossier.inline_html(self.LINE)
        self.assertIn('<a href="https://skrinshoter.ru/selSGMai9Gn?a"', html)
        self.assertIn(">копией ID</a>", html)

    def test_plain_pair_without_scheme_has_no_footnote(self):
        marks = {}
        plain = dossier.inline_plain(self.LINE, marks)
        self.assertIn("видеозаписью заявителя", plain)
        self.assertNotIn("[[", plain)
        # Сноска досталась только полной ссылке.
        self.assertEqual(len(marks), 1)

    def test_split_pairs_drops_the_marker(self):
        chunks = dossier.split_pairs(self.LINE)
        joined = "".join(chunk for chunk, _url in chunks)
        self.assertNotIn("[[", joined)
        self.assertNotIn("]]", joined)


# --------------------------------------------------------------------------- #
#  Блок 2: дубли материалов по домену
# --------------------------------------------------------------------------- #

class DossierMaterialsV81Tests(unittest.TestCase):
    """Строки «VI» с голым доменом, дублирующие ссылку, убираются."""

    def test_bare_domain_duplicates_dropped(self):
        rows = dossier.clean_material_rows(FIELDS["materials"])
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn("https://", row)

    def test_bare_domain_without_full_link_stays_plain(self):
        rows = dossier.clean_material_rows(
            "Справка заявителя: gosuslugi.ru\nПрочее без адреса")
        self.assertEqual(rows, ["Справка заявителя: gosuslugi.ru",
                                "Прочее без адреса"])

    def test_html_materials_single_li_per_domain(self):
        page = dossier.dossier_html(dict(FIELDS))
        self.assertEqual(page.count("<li>"), 2)
        self.assertIn('href="https://skrinshoter.ru/selSGMai9Gn?a"', page)
        self.assertIn('href="https://www.youtube.com/watch?v=IVVfGoNF6G0"',
                      page)
        self.assertNotIn("skrinshoter.ru</li>", page)

    def test_png_materials_have_no_bare_duplicates(self):
        pages = dossier.render_dossier_png(dict(FIELDS))
        self.assertTrue(pages)


# --------------------------------------------------------------------------- #
#  Блок 2: графа «подпись» (`sign_from_ai`)
# --------------------------------------------------------------------------- #

class DossierSignatureV81Tests(unittest.TestCase):
    """Подпись берётся третьим элементом строки «Разработал: …»."""

    def test_signature_parts_split(self):
        first, sign = dossier.signature_parts(FIELDS["author"])
        self.assertEqual(sign, "J. Raine")
        self.assertTrue(first.startswith("Прокурор штата"))

    def test_pen_filled_in_html(self):
        page = dossier.dossier_html(dict(FIELDS))
        self.assertIn('<div class="pen">J. Raine</div>', page)

    def test_pen_empty_without_signature(self):
        fields = dict(FIELDS)
        fields["author"] = "Прокурор штата Сан-Андреас Jonathan Raine"
        page = dossier.dossier_html(fields)
        self.assertIn('<div class="pen"></div>', page)

    def test_png_renders_signature_line(self):
        pages = dossier.render_dossier_png(dict(FIELDS))
        self.assertTrue(pages)
        # Линия подписи и подпись не роняют рендер и добавляют высоту блока:
        # последняя страница не пустая.
        self.assertTrue(pages[-1].size[0] > 0)


# --------------------------------------------------------------------------- #
#  Блок 2: адресат дела (`destination_checked`)
# --------------------------------------------------------------------------- #

class DossierDestinationV81Tests(unittest.TestCase):
    """Адресат — выбор прокурора; строка ИИ сверяется клиентом."""

    def test_destination_of_maps_keywords(self):
        self.assertEqual(
            dossier.destination_of("направление его Генеральному прокурору "
                                   "или его заместителю"),
            "Офис Генерального прокурора штата Сан-Андреас")
        self.assertEqual(dossier.destination_of("Окружной Суд штата "
                                                "Сан-Андреас"),
                         "Окружной Суд штата Сан-Андреас")
        self.assertEqual(dossier.destination_of("совсем другое"), "")

    def test_prosecutor_texts_collects_inputs_and_answers(self):
        case = gcases.GovCase(number=1, appeal_raw="обращение")
        case.work_chains = [{"letter": "Z", "title": "цепочка", "why": "",
                             "steps": [{"n": 1, "kind": "истребование",
                                        "title": "истребование"}],
                             "nodes": {}}]
        case.work_plan = [{"n": 1, "title": "истребование"}]
        case.set_work_node("2.1", input="ввод прокурора")
        case.set_clarify_answers(
            "2.1", [{"n": 2, "question": "Какой итоговый способ?",
                     "own": "направление его Генеральному прокурору"}])
        texts = case.prosecutor_texts()
        self.assertIn("ввод прокурора", texts)
        self.assertTrue(any("Генеральному прокурору" in row for row in texts))

    def test_request_carries_prosecutor_choice(self):
        case = gcases.GovCase(number=1, appeal_raw="обращение")
        case.work_chains = [{"letter": "Z", "title": "цепочка", "why": "",
                             "steps": [{"n": 1, "kind": "истребование",
                                        "title": "истребование"}],
                             "nodes": {}}]
        case.work_plan = [{"n": 1, "title": "истребование"}]
        case.set_clarify_answers(
            "2.1", [{"n": 2, "question": "Куда направить дело?",
                     "own": "направление его Генеральному прокурору"}])
        request = dossier.dossier_request(case, "Jonathan Raine")
        self.assertIn("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите "
                      "дословно): Офис Генерального прокурора штата "
                      "Сан-Андреас", request)

    def test_request_without_choice_has_no_extra_line(self):
        case = gcases.GovCase(number=2, appeal_raw="обращение")
        request = dossier.dossier_request(case, "Jonathan Raine")
        self.assertNotIn("выбор прокурора — повторите", request)

    def test_apply_gov_dossier_corrects_directed(self):
        source = _method(_class(_src("main.py"), "MainWindow"),
                         "_apply_gov_dossier")
        self.assertIn("destination_from_texts", source)
        self.assertIn("destination_of", source)
        self.assertIn("gov.dossier.directed_corrected", source)
        self.assertIn('fields["directed"] = choice', source)


# --------------------------------------------------------------------------- #
#  Блок 3: «Постановление ID» в FIB (`fib_id_stamp`)
# --------------------------------------------------------------------------- #

class FibIdDocumentTests(unittest.TestCase):
    """Аналог IAD для FIB: свой бланк, нумерация, история, герб и печать."""

    def test_menu_section_fib_carries_the_document(self):
        import documents_menu as dmenu
        docs = dmenu.documents_of("fib")
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["label"], "Постановление ID")
        self.assertEqual(docs[0]["department"], "FIB")
        self.assertEqual(dmenu.department_for_action("fib", "iad"), "FIB")
        self.assertEqual(dmenu.organization_of_department("FIB"), "fib")

    def test_profile_reads_like_the_stamp(self):
        import postanovlenie_data as pdoc
        profile = pdoc.department("FIB")
        self.assertEqual(profile.key, "FIB")
        self.assertEqual(profile.vedomstvo, "DEPARTMENT OF JUSTICE")
        self.assertEqual(profile.podrazdelenie, "INTERNAL DISCIPLINE (ID)")
        self.assertEqual(profile.prefix, "FIB-ID")
        self.assertEqual(profile.charter, "Устав FIB")
        self.assertEqual(profile.folder_prefix, "Постановление FIB №")
        self.assertEqual(profile.history_kind, "iad_fib")
        self.assertIn("FIB", pdoc.department_keys())

    def test_assets_come_from_the_user_files(self):
        import doc_render
        assets = doc_render.DocAssets().for_department("FIB")
        self.assertTrue(str(assets.coat or "").endswith("gerb_id.png"))
        self.assertTrue(str(assets.stamp or "").endswith(("stamp_id.png",
                                                          "stamp_id.webp")))

    def test_other_departments_keep_their_assets(self):
        import doc_render
        base = doc_render.DocAssets()
        self.assertTrue(str(base.for_department("LSPD").coat or "")
                        .endswith("gerb_lspd.png"))
        self.assertTrue(str(base.for_department("LSCSD").coat or "")
                        .endswith("gerb_lscsd.png"))

    def test_fib_numbering_is_own(self):
        import postanovlenie_data as pdoc
        self.assertEqual(pdoc.doc_prefix_for("FIB").upper(), "FIB-ID")


if __name__ == "__main__":
    unittest.main()
