"""tests/test_v85_feedback.py — пины выпуска v85 («Обратная связь.docx»).

ТЗ — выгрузка `Запрос/Постановление_85.7z`, файл «Обратная связь.docx»
(пункты 1–7), решения пользователя приняты в двух раундах уточнений:

* дополнение к правилу выдачи результата — в `Ответ/` уходит не только архив с
  программой, но и ОБЩИЙ архив с промтом и иным запрошенным материалом
  (`docs_plus_promt`): `Документы_выпуска_v85.tar.gz`;
* пункт 1 — объекты из «Документ» тоже скрываются хоткеем «Окно»: все окна
  раздела и их дети (`all`), а по второму нажатию возвращаются ровно те, что
  были открыты (`remember_all`);
* пункт 2 — «Дело»: заявка ушла, ответ получен, но программа его не увидела.
  Ждём дольше (`SERVICE_SETTLE_POLLS` = 12), а после срока показываем причину
  строкой «Ответ не распознан: …» рядом с «Повторить отправку»; заявка
  повторно сама не уходит (`retry_plus_reason`). Там же — единый счёт частей
  дела и узел «3» у заявки дела (`fix_count_and_node`);
* пункт 3 — окно «Уточнение»: стоп-кран «Достаточно — действовать по имеющейся
  информации» в ОДНОМ ряду с «Отправить ответы», и «Отправить ответы» нажимает
  его сама (`silent_after_send`); при переходе на другой узел, выполненном
  подэтапе или закончившихся вопросах окно закрывается само
  (`node_or_substage`);
* пункты 4 и 7 — раунд «Направление дела» (`new_clarify_round`): адресат и
  следующие шаги (суд / допрос / истребование информации) спрашиваются ДО
  заявки (`before_request`), один раз на дело, не больше четырёх вопросов, без
  повтора уже отвеченного (`four_once`); тот же раунд — в «Рассмотреть
  Обращение» (режим `review`);
* пункт 5 — надпись «ds:insideofdead» → «ds@insideofdead» во всех местах
  продукта (`everywhere`);
* промт — выпущен `promt 1.50.txt` (копия 1.49 + блок v85), прежние промты не
  тронуты.

PyQt6 в окружении нет, поэтому GUI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`gov_direction`, `gov_case`, `dossier`, `gov_modes` и `pending_send`.
"""
import ast
import pathlib
import tarfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_direction as gdir  # noqa: E402
import gov_modes as gmodes  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"
WINDOW = "MainWindow"

PROGRAM_ARCHIVE = "TestLegalUniversal_v85_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v85.tar.gz"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


CHAINS = [{"letter": "A",
           "title": "Вариант 1",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О вызове на допрос"}]}]


def _decree_case(number: str = "1", doc_base: str = "0001"):
    """Дело надзорного режима — как `cases_decree/1/case.json` из выгрузки."""
    case = gcase.GovCase(number=number, appeal_raw="Ситуация, установленная "
                                                   "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


def _review_case(number: str = "1", doc_base: str = "0001"):
    """Дело «Рассмотреть Обращение»: принято, цепочка получена."""
    case = gcase.GovCase(number=number, appeal_raw="Прошу провести проверку")
    case.mode = gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


def _answered(case, **extra):
    """Дело с отвеченным раундом «Направление дела»."""
    chosen = {gdir.KEY_DESTINATION: gdir.DESTINATION_OGP,
              gdir.KEY_COURT: gdir.COURT_OPTIONS[0],
              gdir.KEY_INTERROGATION: gdir.INTERROGATION_OPTIONS[1]}
    chosen.update(extra)
    case.set_direction(chosen)
    return case


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.41.0 / `universal-embedded-v85` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.41.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-08")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v85", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v85"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v84", _src("diagnostics.py"))
        self.assertNotIn("universal-embedded-v84", _src("native_browser.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.41.0.0"', script)
        self.assertIn('"--product-version=2.41.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.41.0.0", build)
        self.assertIn("TestLegalUniversal_v85", build)
        self.assertIn("(v85)", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v84" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        text = old.read_text(encoding="utf-8")
        self.assertIn('CURRENT_VERSION = "2.40.0"', text)
        self.assertIn("universal-embedded-v84",
                      (REPO / "TestLegalUniversal_v84" / "diagnostics.py")
                      .read_text(encoding="utf-8"))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v85.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v85.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 2", "Пункт 3", "Пункт 4", "Пункт 5",
                     "Пункт 7", "docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all",
                     "Постановление_85.7z", "promt 1.50.txt",
                     "ds@insideofdead", "gov_direction"):
            self.assertIn(mark, text)

    def test_readme_carries_the_v85_block_first(self):
        text = _src("README.md")
        self.assertIn("**v85**", text)
        self.assertIn("2.41.0", text)
        for mark in ("docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all",
                     "promt 1.50.txt", PROGRAM_ARCHIVE, MATERIAL_ARCHIVE):
            self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v85**"), text.index("**v84**"))
        self.assertLess(text.index("**v84**"), text.index("**v83**"))
        self.assertRegex(text, r"Ran \d{4} — OK")


# --------------------------------------------------------------------------- #
#  Правило выдачи результата: два архива в «Ответ»
# --------------------------------------------------------------------------- #

class AnswerFolderTests(unittest.TestCase):
    """`docs_plus_promt`: архив программы + общий архив материала."""

    def test_readme_of_the_answer_folder_states_the_rule(self):
        path = ANSWER / "README.md"
        self.assertTrue(path.is_file(), "нет Ответ/README.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Документы_выпуска_vNN.tar.gz", text)
        self.assertIn("TestLegalUniversal_vNN_полная_версия.tar.gz", text)
        self.assertIn("promt 1.NN.txt", text)
        self.assertIn("docs_plus_promt", text)
        self.assertIn("ровно ДВА архива", text)
        # правило v82 не отменено, а дополнено
        self.assertIn("request_answer_folders", text)

    def test_programme_archive_lies_in_the_answer_folder(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v85/"
        self.assertTrue(any(name.startswith(prefix) for name in names))
        self.assertFalse(any("data/law_base" in name for name in names))
        for required in ("ИСПРАВЛЕНИЯ_v85.md", "README.md", "config.py",
                         "main.py", "gov_direction.py",
                         "tests/test_v85_feedback.py",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "АНАЛИЗ_IB.md"):
            self.assertIn(prefix + required, names)

    def test_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in ("promt 1.50.txt", "ИСПРАВЛЕНИЯ_v85.md",
                         "НАВИГАЦИЯ.md", "АУДИТ_отвергнутые_решения.md",
                         "ВОПРОСЫ_актуальность_законодательной_базы.md",
                         "ИССЛЕДОВАНИЕ_скрытие_GUI_от_записи_NVIDIA_App.md",
                         "Рекомендация.txt"):
            self.assertIn(required, names)
        # код программы в общий архив не дублируется
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_previous_release_archives_are_removed(self):
        for old in (ANSWER / "TestLegalUniversal_v84_полная_версия.tar.gz",
                    ANSWER / "TestLegalUniversal_v83_полная_версия.tar.gz",
                    ANSWER / "Документы_выпуска_v84.tar.gz"):
            self.assertFalse(old.exists(), f"папка «Ответ» не очищена: {old.name}")

    def test_request_folder_is_cleaned_after_the_release(self):
        folder = REPO / "Запрос"
        if not folder.is_dir():
            self.skipTest("папки «Запрос» нет")
        names = sorted(path.name for path in folder.iterdir())
        self.assertEqual(names, ["README.md"])


# --------------------------------------------------------------------------- #
#  Пункт 1: хоткей «Окно» прячет объекты «Документ»
# --------------------------------------------------------------------------- #

class HotkeyHidesDocumentWindowsTests(unittest.TestCase):
    """`all` + `remember_all`: окна раздела прячутся и возвращаются."""

    def test_every_document_window_is_listed(self):
        body = _method(MAIN, WINDOW, "_document_windows")
        for name in ("_documents_menu", "_iad_dialog", "_gov_dialog",
                     "_appeal_dialog", "_gov_cases_dialog", "_fetch_dialog"):
            self.assertIn(f'"{name}"', body)
        # внутренние окна формы прокурора
        for name in ("clarify_window", "docs_window", "facts_window"):
            self.assertIn(f'"{name}"', body)
        self.assertIn('rows.append(("_gov_dialog." + name, window))', body)

    def test_hide_remembers_and_hides_the_windows(self):
        body = _method(MAIN, WINDOW, "_toggle_visibility")
        self.assertIn("self._document_windows()", body)
        self.assertIn("window.hide()", body)
        self.assertIn("self._hidden_document_windows = remembered", body)
        self.assertIn("hotkey.toggle.documents_hidden", body)
        self.assertIn("self._restore_hidden_document_windows()", body)
        # главное окно и оверлей прячутся, как прежде
        self.assertIn("self.hide()", body)
        self.assertIn("self.overlay.hide()", body)

    def test_restore_shows_exactly_the_remembered_windows(self):
        body = _method(MAIN, WINDOW, "_restore_hidden_document_windows")
        self.assertIn('getattr(self, "_hidden_document_windows", None)', body)
        self.assertIn("self._hidden_document_windows = []", body)
        self.assertIn("window.show()", body)
        self.assertIn("window.raise_()", body)
        self.assertIn("hotkey.toggle.documents_restored", body)
        # фокус и «поверх всех» — только у главного окна
        self.assertNotIn("force_topmost", body)

    def test_documents_menu_window_is_kept_as_an_attribute(self):
        body = _method(MAIN, WINDOW, "_open_documents")
        self.assertIn("self._documents_menu = menu", body)
        self.assertIn("menu.exec()", body)
        self.assertIn("finally:", body)
        self.assertIn("self._documents_menu = None", body)

    def test_state_is_initialised(self):
        init = _method(MAIN, WINDOW, "__init__")
        self.assertIn("self._documents_menu = None", init)
        self.assertIn("self._hidden_document_windows = []", init)


# --------------------------------------------------------------------------- #
#  Пункт 2: «Дело» — ответ не увиден
# --------------------------------------------------------------------------- #

class AnswerNotRecognizedTests(unittest.TestCase):
    """`retry_plus_reason`: ждём дольше, показываем причину, повтор — руками."""

    def test_settle_threshold_is_twelve_polls(self):
        self.assertIn("SERVICE_SETTLE_POLLS = 12", _src(MAIN))

    def test_every_refusal_records_its_reason(self):
        body = _method(MAIN, WINDOW, "_gov_service_answer")
        for reason in ("на странице пусто",
                       "только эхо нашей заявки",
                       "текст ответа ещё меняется",
                       "тела ответа нет"):
            self.assertIn(reason, body)
        self.assertIn("self._gov_answer_reason = ANSWER_REASON_NONE", body)
        # причина снимается только на успехе — после всех отказов
        self.assertLess(body.rindex("на странице пусто"),
                        body.index("ANSWER_REASON_NONE"))

    def test_reason_is_reported_when_the_watch_time_is_out(self):
        body = _method(MAIN, WINDOW, "_poll_document_answer")
        self.assertIn("self._report_answer_not_recognized(mode)", body)
        report = body.index("self._report_answer_not_recognized(mode)")
        resend = body.index("self._refresh_gov_resend_button()")
        self.assertLess(report, resend)
        # прежние честные строки по режимам сохранены (пины v71)
        self.assertIn("Ответ ИИ на уточнение не пришёл", body)
        self.assertIn("Ответ с постановлением не пришёл", body)

    def test_report_does_not_resend_the_request_itself(self):
        body = _method(MAIN, WINDOW, "_report_answer_not_recognized")
        self.assertIn("gov.answer.not_recognized", body)
        self.assertIn("set_answer_reason", body)
        self.assertIn("show_answer_reason", body)
        self.assertIn("Ответ не распознан: ", body)
        for forbidden in ("_on_pending_send_restart", "psend.enqueue",
                          "_gov_dossier_request"):
            self.assertNotIn(forbidden, body)

    def test_form_prints_the_reason_next_to_the_resend_button(self):
        setter = _method(UI, DIALOG, "set_answer_reason")
        self.assertIn("answer_reason_label", setter)
        self.assertIn("label.setVisible(bool(text))", setter)
        self.assertIn("resend_btn", setter)
        self.assertIn("ui.gov.answer_reason", setter)
        builder = _method(UI, DIALOG, "_build")
        self.assertIn("self.answer_reason_label = self._label(", builder)
        self.assertIn("root.addWidget(self.answer_reason_label)", builder)
        # подпись стоит под рядом кнопок — рядом с «Повторить отправку»
        self.assertLess(builder.index("self.resend_btn = QPushButton"),
                        builder.index("self.answer_reason_label"))

    def test_show_answer_reason_brings_the_form_back(self):
        body = _method(UI, DIALOG, "show_answer_reason")
        self.assertIn("self.show()", body)
        self.assertIn("self.activateWindow()", body)


class DossierPartsAndNodeTests(unittest.TestCase):
    """`fix_count_and_node`: один счёт частей и узел «3» у заявки дела."""

    def test_part_title_tells_the_real_number_of_parts(self):
        self.assertEqual(
            dossier.part_title(1, 3),
            "часть 1 из 3: общие сведения, преамбула и ход расследования")
        self.assertEqual(
            dossier.part_title(2, 3),
            "часть 2 из 3: правовая оценка, обвинительное заключение и статьи")
        self.assertEqual(dossier.part_title(3, 3),
                         "часть 3 из 3: материалы дела и подпись")
        self.assertEqual(
            dossier.part_title(1, 2),
            "часть 1 из 2: общие сведения, преамбула и ход расследования")
        self.assertEqual(
            dossier.part_title(2, 2),
            "часть 2 из 2: правовая оценка, обвинительное заключение и статьи")
        self.assertEqual(dossier.part_title(1, 1), "")

    def test_parts_note_is_one_count_for_the_prosecutor(self):
        self.assertEqual(dossier.parts_note(2, 2), "Части дела: 2 из 2")
        self.assertEqual(dossier.parts_note(1, 3), "Части дела: 1 из 3")
        self.assertIn("одной заявкой", dossier.parts_note(1, 1))

    def test_request_text_and_file_name_agree_on_the_parts(self):
        case = _decree_case()
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       part=1, parts=2, mode=case.mode)
        self.assertIn("часть 1 из 2", text)
        self.assertNotIn("из 3", text)
        body = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn('f"Заявка (дело, часть {part} из {parts}).txt"', body)
        self.assertIn("dossier.dossier_request(", body)
        # подпись части и имя файла считают parts из одной переменной
        self.assertLess(body.index("request_text = dossier.dossier_request("),
                        body.index("request_name = ("))

    def test_dossier_request_always_belongs_to_node_three(self):
        body = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn('node_kind = "3"', body)
        self.assertLess(body.index("parts = max(1, min(int(parts or 1), 3))"),
                        body.index('node_kind = "3"'))
        self.assertLess(body.index('node_kind = "3"'),
                        body.index("record = psend.build_record("))
        self.assertIn("node_kind=node_kind", body)

    def test_dossier_answer_is_parsed_by_node_three(self):
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn('node_kind = "3"', body)
        self.assertNotIn('_doc_node_kind', body)
        self.assertIn("dossier.parts_note(", body)

    def test_case_dossier_row_keeps_one_count(self):
        case = _decree_case()
        row = case.set_dossier(part=2, parts=2, number="DJA-08122026JR-01")
        self.assertEqual(row["part"], 2)
        self.assertEqual(row["parts"], 2)
        self.assertEqual(dossier.parts_note(row["part"], row["parts"]),
                         "Части дела: 2 из 2")


# --------------------------------------------------------------------------- #
#  Пункт 3: окно «Уточнение»
# --------------------------------------------------------------------------- #

class ClarifyButtonsRowTests(unittest.TestCase):
    """`silent_after_send`: стоп-кран в одном ряду и нажимается вместе."""

    def test_stop_valve_stands_in_the_answers_row(self):
        build = _method(UI, DIALOG, "_build_clarify_window")
        self.assertIn("buttons.addWidget(self.clarify_send_btn)", build)
        self.assertIn("buttons.addWidget(self.clarify_enough_btn, 1)", build)
        self.assertIn("buttons.addWidget(self.clarify_retry_btn)", build)
        self.assertNotIn("stop = QHBoxLayout()", build)
        send = build.index("buttons.addWidget(self.clarify_send_btn)")
        enough = build.index("buttons.addWidget(self.clarify_enough_btn, 1)")
        retry = build.index("buttons.addWidget(self.clarify_retry_btn)")
        self.assertLess(send, enough)
        self.assertLess(enough, retry)
        self.assertEqual(build.count("layout.addLayout(buttons)"), 1)
        self.assertNotIn("layout.addLayout(stop)", build)

    def test_send_answers_presses_the_stop_valve_too(self):
        body = _method(UI, DIALOG, "_clarify_send_answers")
        self.assertIn("self._send_clarify_request(kind)", body)
        self.assertIn("self._clarify_close_after_send(kind)", body)
        self.assertLess(body.index("self._send_clarify_request(kind)"),
                        body.index("self._clarify_close_after_send(kind)"))
        # заявка уходит одна: второй отправки нет
        self.assertEqual(body.count("_send_clarify_request"), 1)

    def test_close_after_send_closes_the_node_rounds(self):
        body = _method(UI, DIALOG, "_clarify_close_after_send")
        self.assertIn("self.case.close_clarify(", body)
        self.assertIn("self.cases.save(self.case)", body)
        self.assertIn("ui.gov.clarify.closed_after_send", body)
        self.assertIn("self._refresh_clarify_state()", body)
        # новой заявки метод не отправляет
        self.assertNotIn("self._send_clarify_request", body)

    def test_close_clarify_keeps_the_answers(self):
        case = _decree_case()
        # Уточнения живут только у адаптивных дел (`ogp_stages.clarify_data`):
        # без `adaptive` стоп-кран не пишет ничего — это правило v68.
        case.adaptive = True
        case.set_node_input("2.1", "Сведения подэтапа")
        row = case.set_clarify_answers(
            "2.1", [{"n": 1, "question": "Что установлено?",
                     "chosen": ["Видеозапись"], "own": "", "text": ""}],
            known="Стало известно о записи")
        # `set_clarify_answers` возвращает РАУД, а не словарь узла
        self.assertEqual(row["known"], "Стало известно о записи")
        case.close_clarify("2.1", note="ответы отправлены")
        node = case.clarify_node("2.1")
        self.assertTrue(node.get("closed"))
        self.assertEqual(len(node.get("rounds") or []), 1)
        self.assertEqual(node["rounds"][0]["known"], "Стало известно о записи")
        self.assertEqual(node["rounds"][0]["answers"][0]["chosen"],
                         ["Видеозапись"])


class ClarifyAutoCloseTests(unittest.TestCase):
    """`node_or_substage`: окно закрывается при переходе."""

    def test_refresh_calls_the_auto_close(self):
        body = _method(UI, DIALOG, "_refresh_clarify_window")
        self.assertIn("self._maybe_close_clarify_window(", body)
        self.assertLess(
            body.index("self._refresh_clarify_buttons("),
            body.index("self._maybe_close_clarify_window("))

    def test_auto_close_waits_while_the_request_is_in_flight(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        self.assertIn("if window is None or waiting:", body)
        self.assertIn("window.hide()", body)
        self.assertIn("ui.gov.clarify.autoclose", body)
        self.assertIn('self._clarify_opened_kind = ""', body)

    def test_auto_close_reasons(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        for reason in ("уточнение больше не предлагается",
                       "уточнение перешло на этап ",
                       " выполнен",
                       " вопросов не осталось"):
            self.assertIn(reason, body)
        # на том же узле с вопросами окно остаётся открытым
        self.assertIn("if not reason:", body)
        self.assertIn("return", body)

    def test_opened_node_is_remembered_when_the_window_is_shown(self):
        body = _method(UI, DIALOG, "show_clarify")
        self.assertIn("self._clarify_opened_kind = str(self._clarify_kind()", body)
        init = _method(UI, DIALOG, "__init__")
        self.assertIn('self._clarify_opened_kind = ""', init)

    def test_node_done_is_read_from_the_case(self):
        body = _method(UI, DIALOG, "_maybe_close_clarify_window")
        self.assertIn("self.case.work_nodes", body)
        self.assertIn('node.get("done")', body)


# --------------------------------------------------------------------------- #
#  Пункты 4 и 7: раунд «Направление дела»
# --------------------------------------------------------------------------- #

class DirectionModuleTests(unittest.TestCase):
    """`gov_direction` — чистая логика раунда (без Qt)."""

    def test_round_has_at_most_four_questions(self):
        self.assertEqual(gdir.MAX_QUESTIONS, 4)
        rows = gdir.questions()
        self.assertEqual(len(rows), 4)
        self.assertEqual(tuple(row["key"] for row in rows), gdir.keys())
        self.assertEqual(gdir.keys(),
                         (gdir.KEY_DESTINATION, gdir.KEY_COURT,
                          gdir.KEY_INTERROGATION, gdir.KEY_INFORMATION))

    def test_both_modes_ask_the_same_round(self):
        self.assertEqual([row["key"] for row in gdir.questions("review")],
                         [row["key"] for row in gdir.questions("decree")])

    def test_destination_options_are_the_canonical_rules(self):
        spec = gdir.question(gdir.KEY_DESTINATION)
        self.assertEqual(spec["options"],
                         (gdir.DESTINATION_OGP, gdir.DESTINATION_COURT))
        self.assertEqual(dossier.destination_of(gdir.DESTINATION_OGP),
                         gdir.DESTINATION_OGP)
        self.assertEqual(dossier.destination_of(gdir.DESTINATION_COURT),
                         gdir.DESTINATION_COURT)

    def test_next_step_questions_offer_court_interrogation_information(self):
        titles = " ".join(row["title"] for row in gdir.questions())
        for word in ("суд", "допрос", "информаци"):
            self.assertIn(word, titles.lower())
        self.assertEqual(gdir.STEP_TITLES[gdir.KEY_COURT],
                         "передача дела в суд")
        self.assertEqual(gdir.STEP_TITLES[gdir.KEY_INTERROGATION],
                         "вызов на допрос")
        self.assertEqual(gdir.STEP_TITLES[gdir.KEY_INFORMATION],
                         "истребование информации")

    def test_yes_and_no_options_become_marks(self):
        self.assertEqual(
            gdir.normalize_choice(gdir.KEY_COURT, gdir.COURT_OPTIONS[0]),
            gdir.YES)
        self.assertEqual(
            gdir.normalize_choice(gdir.KEY_COURT, gdir.COURT_OPTIONS[1]),
            gdir.NO)
        self.assertEqual(
            gdir.normalize_choice(gdir.KEY_DESTINATION,
                                  gdir.DESTINATION_OGP),
            gdir.DESTINATION_OGP)
        self.assertEqual(gdir.normalize_choice(gdir.KEY_COURT, ""), "")

    def test_apply_merges_answers_and_marks_the_round_asked(self):
        row = gdir.apply({}, {gdir.KEY_DESTINATION: gdir.DESTINATION_COURT})
        self.assertTrue(row["asked"])
        self.assertTrue(row["when"])
        self.assertEqual(row["destination"], gdir.DESTINATION_COURT)
        row = gdir.apply(row, {gdir.KEY_COURT: gdir.COURT_OPTIONS[1]})
        self.assertEqual(sorted(row["answers"]),
                         [gdir.KEY_COURT, gdir.KEY_DESTINATION])
        self.assertEqual(gdir.declined_steps(row), ["передача дела в суд"])
        self.assertEqual(gdir.next_steps(row), [])

    def test_answered_questions_are_not_asked_again(self):
        row = gdir.apply({}, {gdir.KEY_DESTINATION: gdir.DESTINATION_OGP,
                              gdir.KEY_COURT: gdir.COURT_OPTIONS[0]})
        pending = gdir.pending(row)
        self.assertEqual([item["key"] for item in pending],
                         [gdir.KEY_INTERROGATION, gdir.KEY_INFORMATION])
        self.assertTrue(gdir.answered(row, gdir.KEY_DESTINATION))
        self.assertFalse(gdir.answered(row, gdir.KEY_INFORMATION))

    def test_request_lines_carry_the_choice_verbatim(self):
        row = gdir.apply({}, {gdir.KEY_DESTINATION: gdir.DESTINATION_OGP,
                              gdir.KEY_COURT: gdir.COURT_OPTIONS[0],
                              gdir.KEY_INTERROGATION:
                                  gdir.INTERROGATION_OPTIONS[1]})
        lines = gdir.request_lines(row)
        self.assertEqual(lines[0], gdir.DESTINATION_LINE + gdir.DESTINATION_OGP)
        self.assertIn(gdir.NEXT_STEPS_LINE, lines)
        self.assertIn("  передача дела в суд", lines)
        self.assertIn(gdir.DECLINED_LINE, lines)
        self.assertIn("  вызов на допрос", lines)
        self.assertEqual(gdir.request_lines({}), [])

    def test_summary_and_mismatch_are_human_readable(self):
        row = gdir.apply({}, {gdir.KEY_DESTINATION: gdir.DESTINATION_OGP})
        self.assertTrue(gdir.summary(row).startswith("Направление дела:"))
        self.assertEqual(gdir.summary({}), "")
        text = gdir.mismatch(row, "Окружной Суд штата Сан-Андреас")
        self.assertIn(gdir.DESTINATION_OGP, text)
        self.assertIn("Окружной Суд штата Сан-Андреас", text)
        self.assertEqual(gdir.mismatch(row, gdir.DESTINATION_OGP), "")
        self.assertEqual(gdir.mismatch({}, "Окружной Суд штата Сан-Андреас"), "")

    def test_due_is_raised_once_when_the_information_is_enough(self):
        case = _decree_case()
        self.assertFalse(gdir.due({}, case, case.mode))
        case.set_dossier(need="yes")
        self.assertTrue(gdir.due({}, case, case.mode))
        row = gdir.apply({}, {gdir.KEY_DESTINATION: gdir.DESTINATION_OGP})
        self.assertFalse(gdir.due(row, case, case.mode))
        self.assertFalse(gdir.due({}, None, "decree"))

    def test_due_accepts_a_finished_chain_without_the_dossier_mark(self):
        # Дело без вариантов цепочки: `current_plan()` читает `work_plan`,
        # поэтому единственный выполненный шаблон делает цепочку отработанной.
        case = gcase.GovCase(number="2", appeal_raw="Прошу провести проверку")
        case.mode = gmodes.MODE_REVIEW
        case.work_plan = [{"n": 1, "title": "Шаг", "done": True}]
        self.assertTrue(case.work_done())
        self.assertTrue(gdir.due({}, case, case.mode))
        # незаконченная цепочка поводом не считается
        other = _review_case(number="3")
        self.assertFalse(other.work_done())
        self.assertFalse(gdir.due({}, other, other.mode))


class DirectionCaseTests(unittest.TestCase):
    """Раунд живёт в деле: `case.direction` и заявки обоих режимов."""

    def test_case_field_defaults_to_an_empty_round(self):
        case = gcase.GovCase(number="1")
        self.assertEqual(case.direction, {})
        self.assertEqual(case.direction_answers(), {})
        self.assertFalse(case.direction_due())
        self.assertEqual(case.direction_destination(), "")
        self.assertEqual(case.direction_summary(), "")

    def test_set_direction_writes_and_saves_the_choice(self):
        case = _decree_case()
        case.set_dossier(need="yes")
        self.assertTrue(case.direction_due())
        row = case.set_direction({gdir.KEY_DESTINATION: "Окружной суд"})
        self.assertTrue(row["asked"])
        self.assertEqual(case.direction_destination(),
                         gdir.DESTINATION_COURT)
        self.assertFalse(case.direction_due())
        self.assertEqual(len(case.direction_pending()), 3)
        self.assertIn("Окружной Суд штата Сан-Андреас",
                      case.direction_summary())

    def test_direction_survives_the_round_trip_to_disk(self):
        case = _answered(_decree_case())
        data = case.to_dict()
        self.assertIn("direction", data)
        restored = gcase.GovCase.from_dict(data)
        self.assertEqual(restored.direction_answers(),
                         case.direction_answers())
        self.assertEqual(restored.direction_destination(),
                         gdir.DESTINATION_OGP)

    def test_old_case_json_without_the_field_is_accepted(self):
        case = gcase.GovCase.from_dict({"number": "7", "appeal_raw": "текст"})
        self.assertEqual(case.direction, {})
        broken = gcase.GovCase.from_dict({"number": "7", "direction": "нет"})
        self.assertEqual(broken.direction, {})

    def test_dossier_request_carries_the_destination_and_the_steps(self):
        case = _answered(_decree_case())
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       mode=case.mode)
        self.assertIn(gdir.DESTINATION_LINE + gdir.DESTINATION_OGP, text)
        self.assertIn(gdir.NEXT_STEPS_LINE, text)
        self.assertIn("передача дела в суд", text)
        self.assertIn(gdir.DECLINED_LINE, text)
        self.assertIn("вызов на допрос", text)
        # адресат печатается один раз
        self.assertEqual(text.count(gdir.DESTINATION_LINE), 1)

    def test_request_without_the_round_is_unchanged(self):
        case = _decree_case()
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       mode=case.mode)
        self.assertNotIn(gdir.NEXT_STEPS_LINE, text)
        self.assertNotIn(gdir.DECLINED_LINE, text)
        self.assertEqual(dossier.destination_lines(case, ""), [])

    def test_prosecutor_choice_wins_over_his_own_texts(self):
        case = _decree_case()
        case.own_decision = "Направить материал в окружной суд"
        self.assertEqual(dossier.destination_from_texts(
            *case.prosecutor_texts()), gdir.DESTINATION_COURT)
        case.set_direction({gdir.KEY_DESTINATION: gdir.DESTINATION_OGP})
        self.assertEqual(dossier.direction_destination(case),
                         gdir.DESTINATION_OGP)
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       mode=case.mode)
        self.assertIn(gdir.DESTINATION_LINE + gdir.DESTINATION_OGP, text)
        self.assertNotIn(gdir.DESTINATION_LINE + gdir.DESTINATION_COURT, text)

    def test_chain_requests_of_both_modes_carry_the_block(self):
        decree = _answered(_decree_case())
        text = gcase.gap_request(decree, "Jonathan Raine", round2=True)
        self.assertIn(gdir.DESTINATION_LINE + gdir.DESTINATION_OGP, text)
        review = _answered(_review_case())
        text = gcase.intake_request(review, "Jonathan Raine",
                                    mode=gmodes.MODE_REVIEW)
        self.assertIn(gdir.DESTINATION_LINE + gdir.DESTINATION_OGP, text)
        self.assertIn(gdir.NEXT_STEPS_LINE, text)

    def test_chain_requests_without_the_round_are_unchanged(self):
        decree = _decree_case()
        self.assertNotIn(gdir.DESTINATION_LINE,
                         gcase.gap_request(decree, "Jonathan Raine",
                                           round2=True))
        review = _review_case()
        self.assertNotIn(gdir.DESTINATION_LINE,
                         gcase.intake_request(review, "Jonathan Raine",
                                              mode=gmodes.MODE_REVIEW))
        self.assertEqual(gcase.with_direction_block("текст", review), "текст")

    def test_block_is_appended_after_the_request_body(self):
        case = _answered(_review_case())
        text = gcase.with_direction_block("ЗАЯВКА\n", case, case.mode)
        self.assertTrue(text.startswith("ЗАЯВКА\n\n"))
        self.assertTrue(text.endswith("\n"))
        self.assertIn(gdir.DESTINATION_LINE, text)


class DirectionWindowTests(unittest.TestCase):
    """Окно «Направление дела» в форме прокурора (оно же — в обращении)."""

    def test_signal_and_button_exist(self):
        source = _src(UI)
        self.assertIn("direction_answered = pyqtSignal(str)", source)
        self.assertIn('self.direction_btn = QPushButton("Направление дела…")',
                      source)
        row = _method(UI, DIALOG, "_build_adaptive_layer") \
            if "def _build_adaptive_layer" in source else ""
        if not row:
            # кнопка собирается в том же методе, что и слой уточнения
            row = source[source.index("adapt_row = QHBoxLayout()"):]
            row = row[:row.index("self.clarify_state = self._label(")]
        self.assertIn("adapt_row.addWidget(self.direction_btn)", row)
        self.assertIn("self.direction_state", source)

    def test_window_is_built_with_the_round_rules(self):
        build = _method(UI, DIALOG, "_build_direction_window")
        self.assertIn('window.setWindowTitle("Направление дела")', build)
        self.assertIn("window.setModal(False)", build)
        self.assertIn("DIRECTION_WINDOW_MIN_WIDTH", build)
        self.assertIn('self.direction_send_btn = QPushButton("Отправить выбор")',
                      build)
        self.assertIn('self.direction_skip_btn = QPushButton("Пропустить выбор")',
                      build)
        self.assertIn("self._direction_submit()", build)
        self.assertIn("self._direction_skip()", build)

    def test_answered_questions_are_shown_not_asked(self):
        body = _method(UI, DIALOG, "_refresh_direction_window")
        self.assertIn("gdir.pending(direction, self.mode)", body)
        self.assertIn("if key in answers:", body)
        self.assertIn("ответ дан:", body)
        # перенос подписи варианта делает QLabel (сквозной пин v75)
        self.assertIn("option_label.setWordWrap(True)", body)
        self.assertIn('direction_check = QCheckBox("")', body)
        self.assertIn("CLARIFY_SINGLE_CHOICE_STYLE", body)
        self.assertNotIn("QRadioButton", body)

    def test_chosen_values_are_read_from_the_boxes(self):
        body = _method(UI, DIALOG, "_direction_chosen")
        self.assertIn("direction_check.isChecked()", body)
        self.assertIn("chosen[str(key)] = str(option)", body)

    def test_submit_saves_the_choice_and_continues_the_request(self):
        finish = _method(UI, DIALOG, "_direction_finish")
        self.assertIn("self.case.set_direction(chosen)", finish)
        self.assertIn("self.cases.save(self.case)", finish)
        self.assertIn("ui.gov.direction.answered", finish)
        self.assertIn("window.hide()", finish)
        self.assertIn('if resume == "chains":', finish)
        self.assertIn("self._send_gap_chains_request()", finish)
        self.assertIn("self.direction_answered.emit(str(self.case.number))",
                      finish)
        submit = _method(UI, DIALOG, "_direction_submit")
        self.assertIn("self._direction_chosen()", submit)
        self.assertIn("QMessageBox.information", submit)

    def test_skip_closes_the_round_without_an_answer(self):
        body = _method(UI, DIALOG, "_direction_skip")
        self.assertIn("self._direction_finish(", body)
        self.assertIn("Пропустить выбор", _method(UI, DIALOG,
                                                  "_build_direction_window"))

    def test_chain_request_waits_for_the_round(self):
        body = _method(UI, DIALOG, "_send_gap_chains_request")
        self.assertIn("self.case.direction_due()", body)
        self.assertIn('self.open_direction("chains")', body)
        self.assertLess(body.index("self.case.direction_due()"),
                        body.index("text = cases.intake_request("))

    def test_client_opens_the_round_before_the_dossier_request(self):
        gate = _method(MAIN, WINDOW, "_gov_direction_gate")
        self.assertIn("gdir.due(direction, case, mode)", gate)
        self.assertIn("_gov_direction_asked", gate)
        self.assertIn("gov.direction.asked", gate)
        self.assertIn('opener("dossier")', gate)
        self.assertIn('self._gov_dossier_blocked = "direction"', gate)
        request = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn("self._gov_direction_gate(case, window_mode)", request)
        self.assertLess(
            request.index("self._gov_direction_gate(case, window_mode)"),
            request.index("request_text = dossier.dossier_request("))

    def test_client_repeats_the_dossier_request_after_the_answer(self):
        body = _method(MAIN, WINDOW, "_on_gov_direction_answered")
        self.assertIn("gov.direction.answered", body)
        self.assertIn("self._gov_service_case(number)", body)
        self.assertIn("case.dossier_due()", body)
        self.assertIn("self._gov_dossier_request(case)", body)
        self.assertIn('self._gov_dossier_blocked = ""', body)
        source = _src(MAIN)
        self.assertIn("dlg.direction_answered.connect(", source)

    def test_manual_dossier_button_does_not_override_the_round_status(self):
        body = _method(MAIN, WINDOW, "_on_gov_dossier_requested")
        self.assertIn('if blocked == "direction":', body)
        self.assertIn("self._gov_dossier_blocked", body)


# --------------------------------------------------------------------------- #
#  Пункт 5: надпись обратной связи
# --------------------------------------------------------------------------- #

class FeedbackLabelTests(unittest.TestCase):
    """`everywhere`: «ds@insideofdead» во всех местах продукта."""

    def test_main_screen_label(self):
        self.assertIn('FEEDBACK_LABEL_TEXT = "обратная связь ds@insideofdead"',
                      _src(MAIN))

    def test_trial_gate_mentions_the_same_address(self):
        text = _src("trial_gate.py")
        self.assertEqual(text.count("Обратная связь ds@insideofdead"), 3)
        self.assertNotIn("ds:insideofdead", text)

    def test_no_old_spelling_left_in_the_product_code(self):
        for name in ("main.py", "trial_gate.py", "config.py",
                     "postanovlenie_prokuror_ui.py", "ogp_appeal_ui.py",
                     "postanovlenie_ui.py"):
            text = _src(name)
            for line in text.splitlines():
                if "ds:insideofdead" in line and "→" not in line:
                    self.fail(f"{name}: осталась прежняя надпись — {line.strip()}")


# --------------------------------------------------------------------------- #
#  Промт выпуска
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.50.txt`; прежние промты не тронуты."""

    BOUNDARY = "Далее правила проекта и нормативная база:"

    def test_new_prompt_exists_and_is_a_copy_of_the_previous(self):
        old, new = _prompt("promt 1.49.txt"), _prompt("promt 1.50.txt")
        # первая строка та же, поднят только номер версии промта
        self.assertIn("Версия промта: 1.49.", old.splitlines()[0])
        self.assertIn("Версия промта: 1.50.", new.splitlines()[0])
        self.assertEqual(old.splitlines()[0].replace("1.49", "1.50"),
                         new.splitlines()[0])
        # тело 1.49 дословно сохранено: свой блок вставлен перед границей слоёв
        body_old = old.split("\n", 1)[1]
        body_new = new.split("\n", 1)[1]
        cut = body_old.rindex(self.BOUNDARY)
        self.assertIn(body_old[:cut], body_new)
        self.assertTrue(body_new.endswith(body_old[cut:]))
        self.assertGreater(len(new), len(old))
        for mark in ("v85", "Направление дела", "ds@insideofdead",
                     "Ответ не распознан", "Части дела"):
            self.assertIn(mark, new)

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.48.txt", "promt 1.49.txt"):
            text = _prompt(name)
            self.assertNotIn("v85", text)
            self.assertNotIn("gov_direction", text)


# --------------------------------------------------------------------------- #
#  Документы выпуска
# --------------------------------------------------------------------------- #

class ReleaseDocumentsTests(unittest.TestCase):
    """`НАВИГАЦИЯ.md` и `АУДИТ_отвергнутые_решения.md` обновлены."""

    def test_navigation_carries_the_v85_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v85", "2.41.0", "docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all",
                     "gov_direction.py", MATERIAL_ARCHIVE,
                     "Постановление_85.7z"):
            self.assertIn(mark, text)
        # новое правило выдачи результата — в постоянных правилах
        self.assertIn("Общий архив материала", text)

    def test_audit_records_the_rejected_alternatives(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v85", "docs_plus_promt", "retry_plus_reason",
                     "fix_count_and_node", "silent_after_send",
                     "node_or_substage", "new_clarify_round", "before_request",
                     "four_once", "everywhere", "remember_all"):
            self.assertIn(mark, text)
        self.assertIn("## 22.", text)
        # раздел нового выпуска — после раздела v84 (файл растёт вниз)
        self.assertLess(text.index("## 21."), text.index("## 22."))
        self.assertIn("### 22.7", text)

    def test_supervisory_logic_document_mentions_the_release(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        if not path.is_file():
            self.skipTest("нет ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Пометка v85", text)
        self.assertIn("Направление дела", text)


if __name__ == "__main__":
    unittest.main()
