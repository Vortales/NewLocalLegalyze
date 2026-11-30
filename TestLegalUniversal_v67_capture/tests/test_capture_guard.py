"""test_capture_guard.py — тестовая сборка: скрытие окон от записи экрана.

Проверяется ИЗОЛИРОВАННАЯ папка `TestLegalUniversal_v67_capture/`:

1. логика режимов (`capture_guard.MODES`): шесть режимов, порядок, какой флаг
   какому режиму соответствует, откат на `WDA_MONITOR` для Windows старше
   build 19041;
2. безопасная деградация вне Windows: вызовы не падают, режим не применяется,
   отчёт объясняет причину (тесты идут на Linux, PyQt6 в CI нет);
3. диагностика встроенного браузера (`probe_browser`) — прямой вызов на чужом
   HWND обязан быть отклонён, отчёт обязан это объяснить;
4. wiring в `main.py`: список режимов и чип клавиши в шапке, три VK в
   `set_keys`, ветка хоткея, сохранение режима в config, фильтр новых окон
   (без него `QMessageBox` и тултипы остались бы в записи);
5. третья клавиша в `win32_hotkeys` — прежние вызовы `set_keys(toggle, mic)`
   не сломаны;
6. изоляция: боевая папка `TestLegalUniversal_v67/` не тронута (версия 2.23.0,
   модуля `capture_guard.py` там нет), а у тестовой сборки своя метка.

Правок в боевую версию эти тесты не требуют и не вносят.
"""

from __future__ import annotations

import ast
import inspect
import unittest
from pathlib import Path

import capture_guard as cg
import config
import win32_hotkeys

ROOT = Path(__file__).resolve().parent.parent
BATTLE = ROOT.parent / "TestLegalUniversal_v67"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _fn(source: str, name: str) -> str:
    """Тело функции/метода из исходника (по AST — надёжнее срезов)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            start = min([node.lineno] + [child.lineno for child in ast.walk(node)
                                         if hasattr(child, "lineno")])
            end = max(child.end_lineno for child in ast.walk(node)
                      if hasattr(child, "end_lineno") and child.end_lineno)
            lines = source.splitlines()[start - 1:end]
            return "\n".join(lines)
    raise AssertionError(f"в исходнике нет функции {name}")


# --------------------------------------------------------------------------- #
#  1. Режимы
# --------------------------------------------------------------------------- #

class ModeTableTests(unittest.TestCase):
    """Шесть режимов (решение пользователя `set_a`)."""

    def test_six_modes_in_order(self):
        self.assertEqual([mode["id"] for mode in cg.MODES], [0, 1, 2, 3, 4, 5])
        self.assertEqual(len({mode["key"] for mode in cg.MODES}), 6)

    def test_mode_fields_are_filled(self):
        for mode in cg.MODES:
            self.assertTrue(mode["caption"].strip(), mode)
            self.assertGreater(len(mode["hint"]), 40, mode["key"])

    def test_captions_name_the_scope(self):
        captions = [mode["caption"] for mode in cg.MODES]
        self.assertIn("Выключено", captions[0])
        self.assertIn("главное окно", captions[1])
        self.assertIn("Все свои окна", captions[2])
        self.assertIn("попапы", captions[3])
        self.assertIn("Чёрный прямоугольник", captions[4])
        self.assertIn("проба браузера", captions[5])

    def test_next_mode_cycles(self):
        self.assertEqual(cg.next_mode_id(0), 1)
        self.assertEqual(cg.next_mode_id(4), 5)
        self.assertEqual(cg.next_mode_id(5), 0)

    def test_normalise_garbage_is_off(self):
        for value in (None, "", "abc", -3, 99, object()):
            self.assertEqual(cg.normalise_mode(value), cg.MODE_OFF)

    def test_mode_by_id_falls_back_to_off(self):
        self.assertEqual(cg.mode_by_id(42)["id"], cg.MODE_OFF)
        self.assertEqual(cg.mode_by_id("3")["id"], cg.MODE_ALL_POPUPS)


class AffinityChoiceTests(unittest.TestCase):
    """Какому режиму какой флаг Windows соответствует."""

    def test_off_sets_nothing(self):
        self.assertEqual(cg.affinity_for_mode(cg.MODE_OFF), cg.WDA_NONE)
        self.assertFalse(cg.wants_hide(cg.MODE_OFF))

    def test_hiding_modes_use_exclude(self):
        for mode in (cg.MODE_MAIN, cg.MODE_ALL, cg.MODE_ALL_POPUPS,
                     cg.MODE_BROWSER_PROBE):
            self.assertEqual(cg.affinity_for_mode(mode),
                             cg.WDA_EXCLUDEFROMCAPTURE, mode)
            self.assertTrue(cg.wants_hide(mode))

    def test_blackbox_uses_monitor(self):
        self.assertEqual(cg.affinity_for_mode(cg.MODE_BLACKBOX), cg.WDA_MONITOR)

    def test_constants_match_win32(self):
        self.assertEqual(cg.WDA_NONE, 0x00)
        self.assertEqual(cg.WDA_MONITOR, 0x01)
        self.assertEqual(cg.WDA_EXCLUDEFROMCAPTURE, 0x11)
        self.assertEqual(cg.MIN_BUILD_EXCLUDE, 19041)

    def test_popups_only_in_two_modes(self):
        self.assertTrue(cg.includes_popups(cg.MODE_ALL_POPUPS))
        self.assertTrue(cg.includes_popups(cg.MODE_BLACKBOX))
        self.assertFalse(cg.includes_popups(cg.MODE_ALL))
        self.assertFalse(cg.includes_popups(cg.MODE_MAIN))

    def test_probe_only_in_mode_five(self):
        self.assertTrue(cg.wants_probe(cg.MODE_BROWSER_PROBE))
        for mode in (0, 1, 2, 3, 4):
            self.assertFalse(cg.wants_probe(mode), mode)

    def test_resolve_affinity_on_modern_windows(self):
        affinity, note = cg.resolve_affinity(cg.MODE_ALL, build=19045)
        self.assertEqual(affinity, cg.WDA_EXCLUDEFROMCAPTURE)
        self.assertEqual(note, "")

    def test_resolve_affinity_falls_back_on_old_windows(self):
        for build in (10240, 18362, 19040, 0):
            affinity, note = cg.resolve_affinity(cg.MODE_ALL, build=build)
            self.assertEqual(affinity, cg.WDA_MONITOR, build)
            self.assertIn("чёрный прямоугольник", note)

    def test_blackbox_never_falls_back(self):
        affinity, _note = cg.resolve_affinity(cg.MODE_BLACKBOX, build=10240)
        self.assertEqual(affinity, cg.WDA_MONITOR)

    def test_warning_mentions_nvidia_desktop_capture(self):
        self.assertIn("NVIDIA", cg.NVIDIA_WARNING)
        self.assertIn("Desktop capture", cg.NVIDIA_WARNING)
        self.assertIn("NVFBC" if "NVFBC" in cg.NVIDIA_WARNING else "запись",
                      cg.NVIDIA_WARNING)


# --------------------------------------------------------------------------- #
#  2. Деградация вне Windows (CI без PyQt6 и без user32)
# --------------------------------------------------------------------------- #

class NonWindowsTests(unittest.TestCase):
    """Модуль не падает там, где нет Windows: тесты идут на Linux."""

    def test_environment_reports_no_windows(self):
        env = cg.environment()
        self.assertEqual(env["windows"], cg.IS_WINDOWS)
        if not cg.IS_WINDOWS:
            self.assertEqual(env["build"], 0)
            self.assertFalse(env["supports_exclude"])
            self.assertFalse(env["affinity_api"])
        self.assertIsInstance(env["affinity_api"], bool)

    def test_set_affinity_is_safe(self):
        ok, code = cg.set_affinity(12345, cg.WDA_EXCLUDEFROMCAPTURE)
        self.assertIsInstance(ok, bool)
        self.assertIsInstance(code, int)
        if not cg.IS_WINDOWS:
            self.assertFalse(ok)

    def test_get_affinity_is_safe(self):
        self.assertIn(cg.get_affinity(0), (None, 0, 1, 0x11))

    def test_helpers_are_safe_on_zero_hwnd(self):
        self.assertFalse(cg.is_top_level(0))
        self.assertEqual(cg.root_hwnd(0), 0)
        self.assertEqual(cg.class_name(0), "")
        self.assertFalse(cg.is_visible(0))

    def test_apply_mode_off_windows_returns_note(self):
        state = cg.apply_mode(cg.MODE_ALL, 1234, 0)
        self.assertEqual(state["mode"], cg.MODE_ALL)
        self.assertEqual(state["caption"], cg.mode_caption(cg.MODE_ALL))
        if not cg.IS_WINDOWS:
            self.assertIn("Не Windows", state.get("note", ""))
            self.assertIsNone(state["applied"])

    def test_apply_mode_off_is_off(self):
        state = cg.apply_mode(cg.MODE_OFF, 1234, 0)
        self.assertEqual(state["mode"], cg.MODE_OFF)
        self.assertEqual(state["warning"], "")
        if not cg.IS_WINDOWS:
            self.assertIn("Не Windows", state.get("note", ""))

    def test_apply_mode_returns_empty_targets_without_qt(self):
        targets = cg.targets_for_mode(cg.MODE_ALL, 4321)
        self.assertIsInstance(targets, list)
        self.assertEqual(cg.targets_for_mode(cg.MODE_OFF, 4321), [])
        self.assertEqual(cg.targets_for_mode(cg.MODE_MAIN, 4321), [4321])
        self.assertEqual(cg.targets_for_mode(cg.MODE_MAIN, 0), [])

    def test_apply_affinity_counts(self):
        summary = cg.apply_affinity([], cg.WDA_EXCLUDEFROMCAPTURE)
        self.assertEqual(summary["requested"], 0)
        self.assertEqual(summary["ok"], 0)
        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["affinity_name"], "WDA_EXCLUDEFROMCAPTURE")

    def test_qt_helpers_degrade_without_pyqt6(self):
        self.assertIsInstance(cg.qt_top_level_hwnds(), list)
        # Без PyQt6 фильтр не создаётся — и это не ошибка запуска.
        if cg._qt()[1] is None:
            self.assertIsNone(cg.make_filter_class())
            self.assertIsNone(cg.install_qt_filter(lambda: (0, 0, 0)))


class FlagRegistryTests(unittest.TestCase):
    """Реестр помеченных окон: у скрытого окна флаг снимается."""

    def test_remember_and_forget(self):
        cg._FLAGGED.clear()
        cg._remember(111, cg.WDA_EXCLUDEFROMCAPTURE)
        cg._remember(222, cg.WDA_MONITOR)
        self.assertEqual(cg.flagged_hwnds(), [111, 222])
        cg._remember(111, cg.WDA_NONE)
        self.assertEqual(cg.flagged_hwnds(), [222])
        cg._FLAGGED.clear()

    def test_clear_all_reports_summary(self):
        cg._FLAGGED.clear()
        cg._remember(333, cg.WDA_EXCLUDEFROMCAPTURE)
        summary = cg.clear_all()
        self.assertEqual(summary["mode"], cg.MODE_OFF)
        self.assertEqual(summary["affinity"], cg.WDA_NONE)
        cg._FLAGGED.clear()


# --------------------------------------------------------------------------- #
#  3. Диагностика встроенного браузера (решение `inherit_only`)
# --------------------------------------------------------------------------- #

class BrowserProbeTests(unittest.TestCase):
    """Режим 5: пробуем флаг на чужом HWND и честно пишем результат."""

    def test_probe_without_browser_explains(self):
        probe = cg.probe_browser(0, 0)
        self.assertEqual(probe["browser_hwnd"], 0)
        self.assertFalse(probe["direct_set_ok"])
        self.assertIn("Браузер ещё не запущен", probe["verdict"])

    def test_probe_fields_are_present(self):
        probe = cg.probe_browser(0, 0)
        for key in ("mode", "browser_hwnd", "main_hwnd", "browser_class",
                    "browser_visible", "browser_root",
                    "browser_is_child_of_main", "browser_is_top_level",
                    "main_affinity", "browser_affinity_before",
                    "direct_set_ok", "direct_set_error",
                    "direct_set_error_text", "browser_affinity_after",
                    "verdict", "checked_at"):
            self.assertIn(key, probe)

    def test_probe_on_foreign_hwnd_is_not_a_crash(self):
        probe = cg.probe_browser(1, 2, cg.MODE_BROWSER_PROBE)
        self.assertIsInstance(probe["direct_set_ok"], bool)
        self.assertIsInstance(probe["verdict"], str)
        self.assertTrue(probe["verdict"])

    def test_error_names_explain_typical_codes(self):
        expected = {5: "ERROR_ACCESS_DENIED", 6: "ERROR_INVALID_HANDLE",
                    8: "ERROR_NOT_ENOUGH_MEMORY", 87: "ERROR_INVALID_PARAMETER",
                    1400: "ERROR_INVALID_WINDOW_HANDLE"}
        for code, name in expected.items():
            self.assertIn(name, cg.error_text(code))
        self.assertIn("чужой процесс", cg.error_text(5))
        self.assertIn("безрамное", cg.error_text(8))
        self.assertIn("верхнего уровня", cg.error_text(87))
        self.assertIn("GetLastError=4242", cg.error_text(4242))


# --------------------------------------------------------------------------- #
#  4. Отчёт
# --------------------------------------------------------------------------- #

class ReportTests(unittest.TestCase):
    """Отчёт читается человеком: режим, окружение, отказы, проба, warning."""

    def setUp(self):
        self.state = cg.apply_mode(cg.MODE_BROWSER_PROBE, 1234, 0)
        # Вне Windows `apply_mode` честно ничего не применяет, поэтому пробу
        # браузера кладём в отчёт сами — отчёт обязан её показывать.
        if not self.state.get("probe"):
            self.state["probe"] = cg.probe_browser(0, 1234, cg.MODE_BROWSER_PROBE)

    def test_report_mentions_mode_and_environment(self):
        lines = cg.report_lines(self.state)
        self.assertIn(f"Режим: {self.state['caption']}", lines[0])
        self.assertTrue(any(line.startswith("Окружение:") for line in lines))

    def test_report_has_probe_and_warning(self):
        text = cg.report_text(self.state)
        self.assertIn("Проба браузера:", text)
        self.assertIn(cg.NVIDIA_WARNING, text)

    def test_report_shows_failures(self):
        state = dict(self.state)
        state["applied"] = {"requested": 2, "ok": 1, "affinity_name": "WDA_X",
                            "failed": [{"hwnd": 9, "class": "QMessageBox",
                                        "error": 5,
                                        "error_text": "ERROR_ACCESS_DENIED"}]}
        text = cg.report_text(state)
        self.assertIn("Помечено окон: 1 из 2", text)
        self.assertIn("QMessageBox", text)
        self.assertIn("ERROR_ACCESS_DENIED", text)

    def test_save_report_is_safe_without_log_dir(self):
        path = cg.save_report(self.state, folder=None)
        self.assertIsInstance(path, str)


# --------------------------------------------------------------------------- #
#  5. Третья клавиша в win32_hotkeys
# --------------------------------------------------------------------------- #

class CaptureHotkeyTests(unittest.TestCase):
    """Прежние два хоткея не сломаны, третий — листает режимы."""

    def test_ids_are_exported(self):
        self.assertEqual(win32_hotkeys.ID_CAPTURE, 3)
        self.assertEqual(win32_hotkeys.HOTKEY_CAPTURE_ID,
                         win32_hotkeys.ID_CAPTURE)
        self.assertEqual(win32_hotkeys.HOTKEY_TOGGLE_ID, 1)
        self.assertEqual(win32_hotkeys.HOTKEY_MIC_ID, 2)

    def test_third_parameter_is_optional(self):
        signature = inspect.signature(win32_hotkeys.HotkeyMonitor.set_keys)
        self.assertEqual(signature.parameters["capture_vk"].default, 0)

    def test_old_calls_still_work(self):
        monitor = win32_hotkeys.HotkeyMonitor(on_event=lambda key_id: None)
        self.assertTrue(monitor.set_keys(0x71, 0x72))
        self.assertEqual(monitor.keys[win32_hotkeys.ID_CAPTURE], 0)
        self.assertTrue(monitor.clear())

    def test_capture_key_fires(self):
        fired = []
        state = {0x73: False}
        monitor = win32_hotkeys.HotkeyMonitor(on_event=fired.append)
        monitor._get_state = lambda vk: state.get(vk, False)
        monitor.set_keys(0, 0, 0x73)
        monitor.tick(0.0)
        state[0x73] = True
        monitor.tick(0.1)
        self.assertEqual(fired, [win32_hotkeys.HOTKEY_CAPTURE_ID])

    def test_three_keys_fire_independently(self):
        fired = []
        state = {0x71: False, 0x72: False, 0x73: False}
        monitor = win32_hotkeys.HotkeyMonitor(on_event=fired.append)
        monitor._get_state = lambda vk: state.get(vk, False)
        monitor.set_keys(0x71, 0x72, 0x73)
        monitor.tick(0.0)
        for vk, expected in ((0x71, win32_hotkeys.HOTKEY_TOGGLE_ID),
                             (0x72, win32_hotkeys.HOTKEY_MIC_ID),
                             (0x73, win32_hotkeys.HOTKEY_CAPTURE_ID)):
            state[vk] = True
            monitor.tick(1.0 + vk)
            state[vk] = False
        self.assertEqual(fired, [win32_hotkeys.HOTKEY_TOGGLE_ID,
                                 win32_hotkeys.HOTKEY_MIC_ID,
                                 win32_hotkeys.HOTKEY_CAPTURE_ID])


# --------------------------------------------------------------------------- #
#  6. Настройки и идентичность тестовой сборки
# --------------------------------------------------------------------------- #

class ConfigTests(unittest.TestCase):
    """Режим сохраняется в config, метка сборки своя."""

    def test_defaults_have_capture_settings(self):
        self.assertIn("capture_mode", config.DEFAULT_CONFIG)
        self.assertEqual(config.DEFAULT_CONFIG["capture_mode"], 0)
        self.assertIn("hotkey_capture", config.DEFAULT_CONFIG)
        self.assertEqual(config.DEFAULT_CONFIG["hotkey_capture"], "")

    def test_version_is_test_build(self):
        self.assertEqual(config.CURRENT_VERSION, "2.23.1-capture-test")

    def test_release_marks_are_test(self):
        self.assertIn("universal-embedded-v67-capture-test",
                      _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v67-capture-test"',
                      _src("native_browser.py"))
        self.assertIn("2.23.1.0", _src("build_nuitka_standalone.ps1"))
        self.assertIn("--include-module=capture_guard",
                      _src("build_nuitka_standalone.ps1"))


class StorageIsolationTests(unittest.TestCase):
    """Решение `own_dir`: у тестовой сборки своя папка данных.

    Боевая v67 и копия не должны писать в один `%APPDATA%\\Legalyze`: иначе
    общий config.json, общий профиль браузера, общий журнал и блокировка
    «вторая копия уже запущена» связывают две версии, а удалением папки
    программы следы теста не убираются.
    """

    def test_app_dir_name_is_own(self):
        import storage_paths
        self.assertEqual(storage_paths.APP_DIR_NAME, "Legalyze-capture-test")
        self.assertEqual(storage_paths.app_dir().name, "Legalyze-capture-test")
        self.assertEqual(config.APP_DIR.name, "Legalyze-capture-test")

    def test_battle_app_dir_untouched(self):
        text = (BATTLE / "storage_paths.py").read_text(encoding="utf-8")
        self.assertIn("/ 'Legalyze'", text)
        self.assertNotIn("Legalyze-capture-test", text)

    def test_no_legacy_migration_in_test_build(self):
        import storage_paths
        # `migrate_legacy` переименовывает чужие каталоги — в копии он не
        # вызывается: источников нет.
        self.assertEqual(storage_paths.legacy_roots(), [])
        self.assertEqual(storage_paths.migrate_legacy(
            Path(__file__).resolve().parent / "_no_such_dir", []), [])

    def test_fallback_paths_are_own(self):
        self.assertIn("Legalyze-capture-test", _src("browser_trace.py"))
        self.assertIn("Legalyze-capture-test", _src("speech_backend.py"))
        for name in ("browser_trace.py", "speech_backend.py"):
            text = _src(name)
            # Ни одного пути в чужую папку данных — только своя.
            self.assertNotIn('/ "Legalyze" ', text)
            self.assertIn('/ "Legalyze-capture-test" ', text)

    def test_lock_file_lives_in_own_dir(self):
        self.assertIn('instance_lock = QLockFile(str(APP_DIR / \"diagnostic-client.lock\"))',
                      _src("main.py"))


class ExeIdentityTests(unittest.TestCase):
    """Решение `rename_all`: своё имя exe, заголовок окна и AppUserModelID.

    Имя exe важно для диагностики: NVIDIA пишет приложение-«виновника»
    защищённого контента в `ShadowPlay/CaptureCore.log` именно по имени exe.
    """

    EXE = "Legalyze-capture-test.exe"

    def test_nuitka_script_builds_own_exe(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn(f'"--output-filename={self.EXE}"', script)
        self.assertIn(f'"build\\main.dist\\{self.EXE}"', script)
        self.assertNotIn('"--output-filename=Legalyze.exe"', script)

    def test_build_note_describes_own_exe(self):
        text = _src("СБОРКА_NUITKA.txt")
        self.assertIn(f"--output-filename={self.EXE}", text)
        self.assertNotIn("--output-filename=Legalyze.exe", text)
        # Ручная команда и скрипт собирают одно и то же.
        self.assertIn("--include-module=capture_guard", text)
        self.assertIn("--file-version=2.23.1.0", text)

    def test_window_title_is_marked(self):
        source = _src("main.py")
        self.assertIn('self.setWindowTitle("Legalyze (capture test)")', source)
        self.assertIn('app.setApplicationName("Legalyze-capture-test")', source)
        self.assertIn('app.setApplicationDisplayName("Legalyze (capture test)")',
                      source)
        self.assertIn('"legalyze.capture-test.app"', source)

    def test_battle_identity_untouched(self):
        text = (BATTLE / "main.py").read_text(encoding="utf-8")
        self.assertIn('self.setWindowTitle("Legalyze")', text)
        self.assertNotIn("capture-test", text)
        script = (BATTLE / "build_nuitka_standalone.ps1").read_text(encoding="utf-8")
        self.assertIn('"--output-filename=Legalyze.exe"', script)


class IsolationTests(unittest.TestCase):
    """Боевая v67 не тронута: тестовая сборка ничего в ней не меняет."""

    def test_battle_folder_exists(self):
        self.assertTrue(BATTLE.is_dir(), BATTLE)

    def test_battle_version_untouched(self):
        text = (BATTLE / "config.py").read_text(encoding="utf-8")
        self.assertIn('CURRENT_VERSION = "2.23.0"', text)
        self.assertNotIn("capture-test", text)

    def test_battle_has_no_capture_guard(self):
        self.assertFalse((BATTLE / "capture_guard.py").exists())

    def test_battle_main_has_no_capture_wiring(self):
        text = (BATTLE / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("capture_guard", text)
        self.assertNotIn("_capture_setup", text)

    def test_battle_hotkeys_have_two_keys(self):
        text = (BATTLE / "win32_hotkeys.py").read_text(encoding="utf-8")
        self.assertNotIn("ID_CAPTURE", text)

    def test_battle_release_mark_untouched(self):
        text = (BATTLE / "diagnostics.py").read_text(encoding="utf-8")
        self.assertIn("release_revision='universal-embedded-v67'", text)

    def test_docstring_explains_how_to_delete(self):
        self.assertIn("Как удалить тестовую версию", cg.__doc__)
        self.assertIn("TestLegalUniversal_v67_capture", cg.__doc__)


# --------------------------------------------------------------------------- #
#  7. Wiring в main.py
# --------------------------------------------------------------------------- #

class MainWiringTests(unittest.TestCase):
    """Список режимов в шапке, хоткей, фильтр окон, сохранение в config."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src("main.py")

    def test_module_is_imported(self):
        self.assertIn("import capture_guard", self.source)
        self.assertIn("HOTKEY_CAPTURE_ID", self.source)

    def test_setup_is_called_at_startup(self):
        self.assertIn("self._register_hotkeys()\n"
                      "        # Тестовая сборка: перехват новых окон",
                      self.source)
        self.assertIn("self._capture_setup()", self.source)

    def test_setup_installs_filter_and_applies_mode(self):
        body = _fn(self.source, "_capture_setup")
        self.assertIn("capture_guard.install_qt_filter", body)
        self.assertIn("self._capture_state", body)
        self.assertIn("_capture_apply", body)
        self.assertIn('reason="startup"', body)

    def test_combo_is_built_from_modes(self):
        self.assertIn("for mode in capture_guard.MODES:", self.source)
        self.assertIn("self.capture_combo.addItem(mode[\"caption\"], mode[\"id\"])",
                      self.source)
        self.assertIn("top_layout.addWidget(self.capture_combo)", self.source)

    def test_chip_and_combo_are_in_the_header_row(self):
        self.assertIn('self.chip_capture = HotkeyChip("Скрытие"', self.source)
        self.assertIn("top_layout.addWidget(self.chip_capture)", self.source)
        self.assertIn("_choose_capture_hotkey", self.source)

    def test_state_provider_returns_three_values(self):
        body = _fn(self.source, "_capture_state")
        self.assertIn("capture_mode", body)
        self.assertIn("self.winId()", body)
        self.assertIn("browser_host", body)
        self.assertIn("return mode, main_hwnd, browser_hwnd", body)

    def test_hotkey_registers_three_keys(self):
        body = _fn(self.source, "_register_hotkeys")
        self.assertIn('capture_key = self.cfg.get("hotkey_capture", "")', body)
        self.assertIn("vk_capture = VK_MAP.get(capture_key, 0)", body)
        self.assertIn("set_keys(vk_toggle, vk_mic, vk_capture)", body)
        self.assertIn('capture=str(capture_key)', body)

    def test_hotkey_handler_cycles_modes(self):
        body = _fn(self.source, "_on_hotkey")
        self.assertIn("HOTKEY_CAPTURE_ID", body)
        self.assertIn("_capture_cycle_mode", body)

    def test_cycle_saves_config_and_syncs_combo(self):
        body = _fn(self.source, "_capture_cycle_mode")
        self.assertIn("capture_guard.next_mode_id", body)
        self.assertIn('self.cfg["capture_mode"] = mode', body)
        self.assertIn("save_config(self.cfg)", body)
        self.assertIn("blockSignals(True)", body)
        self.assertIn("_capture_apply", body)

    def test_combo_choice_saves_config(self):
        body = _fn(self.source, "_capture_mode_chosen")
        self.assertIn("capture_guard.normalise_mode", body)
        self.assertIn("save_config(self.cfg)", body)
        self.assertIn('_capture_apply(reason="combo")', body)

    def test_apply_logs_everything(self):
        body = _fn(self.source, "_capture_apply")
        self.assertIn("capture_guard.apply_mode", body)
        self.assertIn('"capture.mode_applied"', body)
        self.assertIn('"capture.window_failed"', body)
        self.assertIn("capture_guard.wants_probe", body)
        self.assertIn("capture_guard.save_report", body)
        self.assertIn("_capture_show_report", body)

    def test_hint_shows_nvidia_warning_and_last_result(self):
        body = _fn(self.source, "_capture_refresh_hint")
        self.assertIn("capture_guard.NVIDIA_WARNING", body)
        self.assertIn("capture_guard.mode_hint", body)
        self.assertIn("setToolTip", body)

    def test_report_dialog_is_a_message_box(self):
        body = _fn(self.source, "_capture_show_report")
        self.assertIn("QMessageBox", body)
        self.assertIn("capture_guard.report_text", body)

    def test_hotkey_conflict_checks_three_keys(self):
        body = _fn(self.source, "_change_hotkey")
        self.assertIn('"hotkey_capture"', body)
        self.assertIn('"hotkey_toggle"', body)
        self.assertIn('"hotkey_mic"', body)

    def test_existing_visibility_hotkey_is_intact(self):
        body = _fn(self.source, "_toggle_visibility")
        self.assertIn("hotkey.toggle.begin", body)
        self.assertIn("force_topmost", body)


class GuardFilterTests(unittest.TestCase):
    """Фильтр новых окон: логика выбора окна и флага (без PyQt6)."""

    def test_guard_filter_state_is_tolerant(self):
        guard = cg.GuardFilter(lambda: (2, 100, 200))
        self.assertEqual(guard.state(), (2, 100, 200))

    def test_guard_filter_state_survives_bad_provider(self):
        def bad():
            raise RuntimeError("нет данных")

        guard = cg.GuardFilter(bad)
        self.assertEqual(guard.state(), (cg.MODE_OFF, 0, 0))

    def test_guard_filter_normalises_mode(self):
        guard = cg.GuardFilter(lambda: (99, "12", None))
        self.assertEqual(guard.state(), (cg.MODE_OFF, 12, 0))

    def test_handle_show_and_hide_are_safe_without_qt(self):
        guard = cg.GuardFilter(lambda: (cg.MODE_ALL, 0, 0))

        class FakeWidget:
            __class_name__ = "FakeWidget"

            def isWindow(self):
                return True

            def isVisible(self):
                return True

            def windowType(self):
                return None

            def winId(self):
                return 0

        guard.handle_show(FakeWidget())
        guard.handle_hide(FakeWidget())
        self.assertIsInstance(guard.last, dict)

    def test_qt_filter_class_builds_only_with_pyqt6(self):
        filter_class = cg.make_filter_class()
        if cg._qt()[1] is None:
            self.assertIsNone(filter_class)
        else:                                   # pragma: no cover - Windows+Qt
            self.assertTrue(hasattr(filter_class, "eventFilter"))


if __name__ == "__main__":
    unittest.main()
