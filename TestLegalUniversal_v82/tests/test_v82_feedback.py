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


if __name__ == "__main__":
    unittest.main()
