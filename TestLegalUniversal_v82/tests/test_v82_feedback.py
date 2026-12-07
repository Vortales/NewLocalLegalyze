"""tests/test_v82_feedback.py — пины выпуска v82 («Обратная связь.docx»).

Блоки ТЗ выгрузок «Постановление_82-1.7z» и «Постановление_82-2.7z»:

* пункт 1 — 30-дневный лимит тестовой версии по мировому времени из сети
  (`trial_30_days`, `ntp_then_https`, `block_without_time`, `startup_only`);
* пункт 2 — папка «FIB-ID-1» внутри «Постановление FIB №1» (`fib_wrapper`);
* пункт 3 — материал пользователя вместо прежних печатей, единый размер и
  поворот печати (`material_replace`, `stamp_uniform_264`, `stamp_random_tilt`);
* пункт 4 — лишние окна браузера («Поиск в Google») при «новом диалоге»
  (`soft_fresh_chat`);
* пункт 5 — «Дело — итог по обращению» без PNG, только HTML
  (`dossier_html_only`);
* пункт 6 — надзорный режим: режим дела, заголовок окна, состояние «Этап 1»
  и автозаявка первого постановления (`decree_case_mode`, `decree_window_title`,
  `decree_auto_first`);
* пункт 7 — форма «Обращение в ОГП» одной колонкой (`ogp_one_column`);
* пункт 8 — надпись «обратная связь ds:insideofdead» в строке состояния
  (`feedback_label_ready`);
* пункт 9 — папки «Запрос» и «Ответ» в корне GitHub (`request_answer_folders`).
"""
import ast
import pathlib
import unittest
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent

import config  # noqa: E402
import doc_render as render  # noqa: E402
import postanovlenie_data as gdata  # noqa: E402
import trial_gate  # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _func(source: str, name: str) -> str:
    """Текст функции/метода верхнего уровня по имени."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


# --------------------------------------------------------------------------- #
#  Пункт 1: 30-дневный лимит по мировому времени
# --------------------------------------------------------------------------- #

class TrialConfigTests(unittest.TestCase):
    """Дата выпуска, срок и сервисы мирового времени — в config."""

    def test_release_settings(self):
        self.assertEqual(config.RELEASE_DATE, "2026-12-07")
        self.assertEqual(config.TRIAL_DAYS, 30)
        self.assertEqual(config.TIME_NTP_HOSTS,
                         ("time.google.com", "pool.ntp.org"))
        self.assertEqual(config.TIME_HTTPS_URLS,
                         ("https://www.google.com/",
                          "https://www.cloudflare.com/"))

    def test_release_date_moves_with_the_version(self):
        # Дата выпуска поднимается каждым выпуском вместе с версией.
        text = _src("config.py")
        at_version = text.find('CURRENT_VERSION = "2.38.0"')
        at_release = text.find('RELEASE_DATE = "2026-12-07"')
        self.assertGreater(at_version, 0)
        self.assertGreater(at_release, at_version)
        self.assertLess(at_release - at_version, 600)


class TrialGateTests(unittest.TestCase):
    """Логика срока: считается только от времени, полученного из сети."""

    RELEASE = date(2026, 12, 7)

    def test_expiry_is_thirty_days_after_release(self):
        self.assertEqual(trial_gate.expiry_date(self.RELEASE, 30),
                         date(2027, 1, 6))
        self.assertEqual(trial_gate.parse_release_date("2026-12-07"),
                         self.RELEASE)
        self.assertEqual(trial_gate.parse_release_date("07.12.2026"),
                         self.RELEASE)
        self.assertIsNone(trial_gate.parse_release_date(""))

    def test_inside_the_term_is_allowed(self):
        got = trial_gate.verdict(datetime(2026, 12, 20, tzinfo=timezone.utc),
                                 self.RELEASE, 30)
        self.assertTrue(got["allowed"])
        self.assertEqual(got["days_left"], 17)

    def test_last_day_is_allowed_and_next_is_blocked(self):
        self.assertTrue(trial_gate.verdict(date(2027, 1, 6), self.RELEASE,
                                           30)["allowed"])
        blocked = trial_gate.verdict(date(2027, 1, 7), self.RELEASE, 30)
        self.assertFalse(blocked["allowed"])
        self.assertEqual(blocked["reason"], trial_gate.REASON_EXPIRED)

    def test_without_world_time_the_start_is_blocked(self):
        # Решение `block_without_time`: локальные часы запасным путём не идут.
        got = trial_gate.verdict(None, self.RELEASE, 30)
        self.assertFalse(got["allowed"])
        self.assertEqual(got["reason"], trial_gate.REASON_NO_TIME)

    def test_missing_release_date_blocks(self):
        got = trial_gate.verdict(datetime(2026, 12, 20, tzinfo=timezone.utc),
                                 None, 30)
        self.assertFalse(got["allowed"])
        self.assertEqual(got["reason"], trial_gate.REASON_NO_RELEASE)

    def test_check_without_network_stays_pure(self):
        got = trial_gate.check(now=datetime(2026, 12, 20, tzinfo=timezone.utc),
                               source="pin", fetch=False)
        self.assertTrue(got["allowed"])
        self.assertEqual(got["source"], "pin")
        self.assertEqual(got["release"], date(2026, 12, 7))

    def test_world_time_has_no_local_clock(self):
        source = _func(_src("trial_gate.py"), "world_time")
        for banned in ("datetime.now", "date.today", "time.time(",
                       "fromtimestamp"):
            self.assertNotIn(banned, source)

    def test_ntp_client_sends_the_sntp_packet(self):
        source = _func(_src("trial_gate.py"), "ntp_time")
        self.assertIn('b"\\x1b" + 47 * b"\\0"', source)
        self.assertIn("NTP_EPOCH_DELTA", source)
        self.assertIn("NTP_PORT", source)
        self.assertEqual(trial_gate.NTP_EPOCH_DELTA, 2208988800)
        self.assertEqual(trial_gate.NTP_PORT, 123)

    def test_https_fallback_reads_the_date_header(self):
        source = _func(_src("trial_gate.py"), "https_time")
        self.assertIn('headers.get("Date")', source)
        self.assertIn("parsedate_to_datetime", source)
        self.assertIn('"HEAD"', source)
        self.assertIn('"GET"', source)

    def test_block_texts_name_the_reason_and_the_term(self):
        expired = trial_gate.block_text(
            {"reason": trial_gate.REASON_EXPIRED, "source": "ntp:time.google.com",
             "expiry": date(2027, 1, 6)})
        self.assertIn("истёк", expired[0])
        self.assertIn("06.01.2027", expired[1])
        silent = trial_gate.block_text(
            {"reason": trial_gate.REASON_NO_TIME, "source": "",
             "expiry": date(2027, 1, 6)})
        self.assertIn("мирового времени", silent[0])
        self.assertIn("06.01.2027", silent[1])

    def test_days_left_line_for_the_status(self):
        line = trial_gate.days_left_text(
            {"days_left": 12, "expiry": date(2027, 1, 6)})
        self.assertIn("осталось 12 дн.", line)
        self.assertEqual(trial_gate.days_left_text({"days_left": None}), "")


class TrialStartupTests(unittest.TestCase):
    """Проверка стоит в запуске до рабочего окна (`startup_only`)."""

    def test_gate_runs_before_the_main_window(self):
        source = _src("main.py")
        gate_at = source.find("_trial_gate_or_exit()")
        window_at = source.find("window = MainWindow(cfg, token, user_data)")
        self.assertGreater(gate_at, 0)
        self.assertGreater(window_at, gate_at)

    def test_blocked_start_exits_with_its_own_code(self):
        source = _func(_src("main.py"), "main")
        self.assertIn("EXIT_TRIAL_BLOCKED", source)
        self.assertEqual(
            [line for line in _src("main.py").splitlines()
             if line.startswith("EXIT_TRIAL_BLOCKED")][0].split("=")[1].strip(),
            "17")

    def test_gate_handler_shows_the_reason_and_blocks(self):
        source = _func(_src("main.py"), "_trial_gate_or_exit")
        self.assertIn("trial_gate.check()", source)
        self.assertIn("block_text", source)
        self.assertIn("trial.blocked", source)
        self.assertIn("return False", source)
        # Запасного пути «по локальным часам» нет: отказ проверки — тоже блок.
        self.assertIn("diag.exception(\"main.trial_gate\")", source)

    def test_gate_is_checked_once_at_startup(self):
        source = _src("main.py")
        # Единственная точка проверки — запуск; среди сессии срок не
        # переспрашивается (решение `startup_only`).
        self.assertEqual(source.count("if not _trial_gate_or_exit():"), 1)
        self.assertEqual(source.count("trial_gate.check()"), 1)


# --------------------------------------------------------------------------- #
#  Пункт 2: «FIB-ID-1» внутри «Постановление FIB №1» (`fib_wrapper`)
# --------------------------------------------------------------------------- #

class FibWrapperTests(unittest.TestCase):
    """Обёртка выдачи — по префиксу профиля ведомства, а не по слову IAD."""

    def test_fib_number_is_recognised(self):
        self.assertTrue(gdata.is_iad_number("FIB-ID-1"))
        self.assertEqual(gdata.iad_folder_number("FIB-ID-1"), "1")
        self.assertEqual(gdata.department_of_number("FIB-ID-1"), "FIB")
        self.assertEqual(gdata.folder_department("FIB-ID-1", "LSCSD"), "FIB")

    def test_wrapper_name_is_departmental(self):
        self.assertEqual(gdata.iad_folder_name("FIB-ID-1"),
                         "Постановление FIB №1")
        self.assertEqual(gdata.iad_folder_name("FIB-ID-12", "FIB"),
                         "Постановление FIB №12")
        self.assertEqual(gdata.iad_folder_name("LSCSD-IAD-1"),
                         "Постановление LSCSD №1")
        self.assertEqual(gdata.iad_folder_name("LSPD-IAD-14"),
                         "Постановление LSPD №14")

    def test_document_folder_lies_inside_the_wrapper(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = gdata.doc_folder(tmp, "FIB-ID-1", department_key="FIB")
            self.assertEqual(folder.parent.name, "Постановление FIB №1")
            self.assertEqual(folder.name, "FIB-ID-1")

    def test_infixes_are_taken_from_the_profiles(self):
        self.assertEqual(gdata._IAD_INFIXES, ("IAD", "ID"))
        source = _src("postanovlenie_data.py")
        self.assertIn("def _iad_infixes()", source)
        self.assertIn('"|".join(_IAD_INFIXES)', source)

    def test_legacy_numbers_keep_their_meaning(self):
        self.assertTrue(gdata.is_iad_number("IAD-7"))
        self.assertEqual(gdata.department_of_number("IAD-7"), "LSCSD")
        self.assertFalse(gdata.is_iad_number("AG-1"))
        self.assertFalse(gdata.is_iad_number("0001-2"))


# --------------------------------------------------------------------------- #
#  Пункт 3: материал пользователя, единый размер и поворот печати
#  (`material_replace`, `stamp_uniform_264`, `stamp_random_tilt`)
# --------------------------------------------------------------------------- #

class MaterialReplaceTests(unittest.TestCase):
    """Файлы из папки «Материал» заменили прежние в `data/`."""

    SIZES = {"gerb_id.png": (2048, 2048),
             "stamp_id.png": (992, 1040),
             "stamp_lscsd.png": (2048, 2048),
             "stamp_lspd.png": (2109, 1987)}

    def test_new_material_is_in_data(self):
        from PIL import Image
        for name, size in self.SIZES.items():
            path = ROOT / "data" / name
            self.assertTrue(path.is_file(), f"нет data/{name}")
            self.assertEqual(Image.open(path).size, size, name)

    def test_department_assets_find_the_new_files(self):
        assets = render.DocAssets(ROOT).for_department("FIB")
        self.assertTrue(str(assets.coat).endswith("gerb_id.png"))
        self.assertTrue(str(assets.stamp).endswith("stamp_id.png"))
        lspd = render.DocAssets(ROOT).for_department("LSPD")
        self.assertTrue(str(lspd.stamp).endswith("stamp_lspd.png"))
        lscsd = render.DocAssets(ROOT).for_department("LSCSD")
        self.assertTrue(str(lscsd.stamp).endswith("stamp_lscsd.png"))


class StampUniformTests(unittest.TestCase):
    """Единый размер печати 264 px на обоих бланках постановлений."""

    def test_size_is_ten_percent_above_v79(self):
        self.assertEqual(render.IAD_STAMP_SIZE_V79, 240)
        self.assertEqual(render.STAMP_SIZE_STEP, 1.10)
        self.assertEqual(render.STAMP_UNIFORM_SIZE, 264)
        self.assertEqual(render.GOV_STAMP_SIZE, 264)
        self.assertEqual(render.IAD_STAMP_SIZE, 264)
        self.assertEqual(render.MIN_IAD_STAMP_SIZE, 165)

    def test_both_blanks_get_the_same_size(self):
        self.assertEqual(render.stamp_geometry(1200, True)[0], 264)
        self.assertEqual(render.stamp_geometry(1200, False)[0], 264)

    def test_stamp_never_rises_above_the_text(self):
        for text_bottom in (0, 800, 1500, 1900, 2000):
            for government in (True, False):
                size, top, center_x = render.stamp_geometry(text_bottom,
                                                            government)
                self.assertGreaterEqual(size, render.MIN_IAD_STAMP_SIZE)
                self.assertLessEqual(size, render.STAMP_UNIFORM_SIZE)
                self.assertGreaterEqual(top, text_bottom + 8)
                self.assertGreater(center_x, render.MARGIN_X)

    def test_dossier_pages_are_untouched(self):
        # Страницы «Дела» не трогаем: у «Дела» своя печать в HTML.
        source = _src("dossier.py")
        self.assertIn(".sign .stamp { width: 132px", source)
        self.assertNotIn("stamp_tilt", source)


class StampTiltTests(unittest.TestCase):
    """Поворот печати на несколько градусов при каждой печати документа."""

    def test_angle_is_small_and_varies(self):
        angles = [render.stamp_tilt() for _ in range(24)]
        for angle in angles:
            self.assertLessEqual(abs(angle), render.STAMP_TILT_MAX)
        self.assertGreater(len(set(angles)), 1)
        self.assertEqual(render.STAMP_TILT_MAX, 4.0)

    def test_tilt_goes_to_the_stamp_only(self):
        source = _src("doc_render.py")
        footer = _func(source, "_draw_footer")
        self.assertIn("tilt=stamp_tilt()", footer)
        paste = _func(source, "_paste_logo")
        self.assertIn("tilt: float | None = None", paste)
        self.assertIn("rotate(float(tilt), resample=Image.BICUBIC, expand=True)",
                      paste)
        for line in source.splitlines():
            if "assets.coat, 260" in line:
                self.assertNotIn("tilt", line)

    def test_tilted_stamp_keeps_its_place_on_the_page(self):
        import tempfile
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "stamp.png"
            # Печать как настоящая: белый фон (его `load_asset` делает
            # прозрачным по цвету углов) и красное кольцо внутри.
            picture = Image.new("RGBA", (200, 200), (255, 255, 255, 255))
            ImageDraw.Draw(picture).ellipse((20, 20, 180, 180),
                                            outline=(200, 30, 30, 255), width=12)
            picture.save(path)
            flat = Image.new("RGBA", (render.PAGE_W, render.PAGE_H),
                             (255, 255, 255, 255))
            tilted = Image.new("RGBA", (render.PAGE_W, render.PAGE_H),
                               (255, 255, 255, 255))
            bottom_flat = render._paste_logo(flat, path, 100, 400, 1000)
            bottom_tilt = render._paste_logo(tilted, path, 100, 400, 1000,
                                             tilt=4.0)
            self.assertEqual(bottom_flat, 1100)
            self.assertEqual(bottom_tilt, bottom_flat)
            self.assertNotEqual(flat.tobytes(), tilted.tobytes())


# --------------------------------------------------------------------------- #
#  Пункт 4: лишние окна браузера при «новом диалоге» (`soft_fresh_chat`)
# --------------------------------------------------------------------------- #

class FreshChatTests(unittest.TestCase):
    """Мягкая перезагрузка страницы: нового окна Chrome не появляется."""

    def test_page_is_remembered_before_the_worker_is_dropped(self):
        source = _method("main.py", "MainWindow",
                         "_restart_browser_for_fresh_chat")
        remembered = source.find('"page", None')
        dropped = source.find("\n        self.worker = None")
        self.assertGreater(remembered, 0)
        self.assertGreater(dropped, remembered)
        self.assertIn("_fresh_chat_reload_page(fresh_page)", source)

    def test_soft_path_navigates_the_existing_page(self):
        source = _method("main.py", "MainWindow", "_fresh_chat_reload_page")
        self.assertIn("def _fresh_chat_reload_page(self, page=None)", source)
        self.assertIn('page.send("Page.navigate", {"url": URL}, timeout=10)',
                      source)
        self.assertIn("_start_web_automation()", source)
        # Жёсткий перезапуск (новое окно браузера) — только сторожем, если
        # страница так и не ожила.
        self.assertNotIn("_restart_browser_hard(", source)

    def test_hard_restart_stays_the_fallback(self):
        source = _method("main.py", "MainWindow",
                         "_restart_browser_for_fresh_chat")
        hard_at = source.find("_restart_browser_hard(")
        soft_at = source.find("_fresh_chat_reload_page(fresh_page)")
        self.assertGreater(hard_at, soft_at)
        watchdog = _method("main.py", "MainWindow", "_fresh_chat_reload_watchdog")
        self.assertIn("_restart_browser_hard(", watchdog)


# --------------------------------------------------------------------------- #
#  Пункт 5: «Дело — итог по обращению» без PNG (`dossier_html_only`)
# --------------------------------------------------------------------------- #

class DossierHtmlOnlyTests(unittest.TestCase):
    """В папке дела остаётся только HTML: страницы PNG не формируются."""

    def setUp(self):
        self.block = _method("main.py", "MainWindow", "_apply_gov_dossier")

    def test_no_png_is_rendered_or_saved(self):
        self.assertNotIn("dossier.render_dossier_png(", self.block)
        self.assertNotIn("dossier.save_dossier_pages(", self.block)
        self.assertIn("png_paths = []", self.block)

    def test_html_is_still_written_and_opened(self):
        self.assertIn("dossier.dossier_html", self.block)
        self.assertIn("html_path.write_text", self.block)
        self.assertIn("_open_dossier_page(html_path)", self.block)
        self.assertIn('png=""', self.block)

    def test_status_speaks_about_html_only(self):
        self.assertIn("собрано: страница HTML", self.block)
        self.assertNotIn("стр. PNG", self.block)

    def test_render_functions_are_kept_for_history(self):
        source = _src("dossier.py")
        self.assertIn("def render_dossier_png(", source)
        self.assertIn("def save_dossier_pages(", source)


if __name__ == "__main__":
    unittest.main()
