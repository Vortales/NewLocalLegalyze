"""capture_guard.py — тестовое скрытие окон от записи экрана (ИЗОЛИРОВАННАЯ сборка).

Назначение модуля
-----------------
Это **тестовая** надстройка к копии v67, созданная только чтобы проверить на
практике, можно ли скрыть объекты клиента от записи экрана (в первую очередь
NVIDIA App, которая пишет весь экран) без потери функционала. Боевая папка
`TestLegalUniversal_v67/` не изменялась и ничего об этом модуле не знает.

Основание — исследование `ИССЛЕДОВАНИЕ_скрытие_GUI_от_записи_NVIDIA_App.md`
в корне репозитория. Коротко его выводы, которые определяют устройство модуля:

* единственный штатный механизм — `SetWindowDisplayAffinity` (user32):
  `WDA_EXCLUDEFROMCAPTURE` (0x11, Windows 10 build 19041+) убирает окно из
  захвата целиком (на его месте видно то, что под ним), `WDA_MONITOR` (0x01,
  Windows 7+) оставляет в записи чёрный прямоугольник;
* функция работает ТОЛЬКО с окнами верхнего уровня и ТОЛЬКО своего процесса —
  поэтому встроенный браузер (внешний Chrome, окно чужого процесса, после
  `SetParent` ещё и дочернее) напрямую не флагается: для него режим 5 делает
  диагностику (см. `probe_browser`);
* дочерние окна наследуют свойство родителя — это и проверяется режимом 5;
* эффект наступает на следующей композиции рабочего стола, поэтому
  короткоживущие попапы (тултипы, списки) могут успеть попасть в кадр — для
  них выделен отдельный режим 3, чтобы утечку было видно отдельно;
* у скрытых окон флаг надо СНЯТЬ: по опубликованным наблюдениям NVIDIA
  считает «защищённым контентом» даже невидимые окна с этим флагом и
  останавливает запись рабочего стола;
* **главная оговорка**: при включённом у NVIDIA «Desktop capture» окно с
  флагом исключения трактуется как защищённый контент, и запись может
  остановиться вовсе (`NVFBC_ERROR_PROTECTED_CONTENT` →
  `CCaptureControl::DisableIR`). Поэтому рядом с переключателем в GUI всегда
  показывается предупреждение, а результат теста надо сверять с логами
  ShadowPlay (`CaptureCore.log`).

Режимы (решение пользователя `set_a`)
-------------------------------------
0. Выключено — флаг снят со всех окон, которые мы успели пометить.
1. Только главное окно — минимум для проверки, что механизм вообще работает.
2. Все свои окна — главное, оверлей, чипы, форма прокурора, «Постановления»,
   «Обстоятельства», диалоги и `QMessageBox` (перехватываются фильтром событий).
3. Всё + попапы и тултипы — дополнительно выпадающие списки, контекстные меню,
   подсказки (режим для оценки утечки первых кадров).
4. Чёрный прямоугольник — то же, что режим 3, но `WDA_MONITOR`: видно, как
   запись показывает исключённое окно в старом варианте (сравнение для NVIDIA).
5. Все окна + проба браузера — режим 2 плюс диагностика встроенного Chrome:
   попытка поставить флаг на его HWND (ожидаем отказ), чтение флага у него и у
   нашего окна, проверка родительства и вывод понятного отчёта.

Как пользоваться
----------------
Режим выбирается списком «Скрытие» в шапке окна, сохраняется в `config.json`
(`capture_mode`) и листается по кругу глобальной клавишей (`hotkey_capture`).
Каждое применение пишется в журнал диагностики (`capture.*`), а режим 5
дополнительно сохраняет отчёт `capture-probe.txt` в папке журнала.

Как удалить тестовую версию
---------------------------
Достаточно удалить папку `TestLegalUniversal_v67_capture/` целиком: на боевую
v67 и прочие выпуски она не ссылается, общих настроек не меняет (у сборки своя
метка `universal-embedded-v67-capture-test`), данные дел хранятся в своих
папках.
"""

from __future__ import annotations

import sys
import time

IS_WINDOWS = sys.platform == "win32"

# `ctypes.wintypes` импортируется только в Windows: на других ОС он бросает
# ValueError, а модуль обязан импортироваться везде (тесты идут офлайн).
try:
    from ctypes import wintypes
except Exception:                                  # pragma: no cover - не Windows
    wintypes = None

# --------------------------------------------------------------------------- #
#  Константы Win32
# --------------------------------------------------------------------------- #

WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011

#: `WDA_EXCLUDEFROMCAPTURE` появился в Windows 10 2004 (build 19041).
MIN_BUILD_EXCLUDE = 19041

#: На старых сборках вместо «окна нет» будет чёрный прямоугольник.
FALLBACK_NOTE = ("Windows старше build 19041: вместо исключения из захвата "
                 "будет чёрный прямоугольник (WDA_MONITOR)")

GA_ROOT = 2

AFFINITY_NAMES = {
    WDA_NONE: "WDA_NONE",
    WDA_MONITOR: "WDA_MONITOR",
    WDA_EXCLUDEFROMCAPTURE: "WDA_EXCLUDEFROMCAPTURE",
}

#: Ошибки Win32, которые реально встречаются при этом вызове.
ERROR_NAMES = {
    0: "OK",
    5: "ERROR_ACCESS_DENIED (чужой процесс или защищённое окно)",
    6: "ERROR_INVALID_HANDLE (HWND уже не существует)",
    8: "ERROR_NOT_ENOUGH_MEMORY (частая реакция на безрамное окно: ставить "
       "флаг ДО смены windowFlags)",
    87: "ERROR_INVALID_PARAMETER (не окно верхнего уровня)",
    1400: "ERROR_INVALID_WINDOW_HANDLE",
}

# --------------------------------------------------------------------------- #
#  Режимы
# --------------------------------------------------------------------------- #

MODE_OFF = 0
MODE_MAIN = 1
MODE_ALL = 2
MODE_ALL_POPUPS = 3
MODE_BLACKBOX = 4
MODE_BROWSER_PROBE = 5

MODES: tuple = (
    {"id": MODE_OFF, "key": "off", "caption": "Выключено",
     "hint": "Флаг снят со всех окон: всё видно и на мониторе, и в записи."},
    {"id": MODE_MAIN, "key": "main", "caption": "1 · Только главное окно",
     "hint": "Минимальная проверка механизма: главное окно исключено из "
             "захвата, остальные окна (диалоги, сообщения) остаются видимыми "
             "в записи."},
    {"id": MODE_ALL, "key": "all", "caption": "2 · Все свои окна",
     "hint": "Главное окно, оверлей, форма прокурора, «Постановления», "
             "«Обстоятельства», диалоги и сообщения — всё исключено из "
             "захвата. Встроенный браузер проверяется режимом 5."},
    {"id": MODE_ALL_POPUPS, "key": "all_popups",
     "caption": "3 · Всё + попапы и тултипы",
     "hint": "То же, что режим 2, плюс выпадающие списки, контекстные меню и "
             "подсказки. Они живут доли секунды, а флаг действует с "
             "следующей композиции экрана — режим показывает реальную утечку."},
    {"id": MODE_BLACKBOX, "key": "blackbox",
     "caption": "4 · Чёрный прямоугольник",
     "hint": "Как режим 3, но WDA_MONITOR: в записи на месте окон чёрные "
             "прямоугольники. Сравнение для NVIDIA — какой из двух флагов она "
             "считает «защищённым контентом»."},
    {"id": MODE_BROWSER_PROBE, "key": "browser_probe",
     "caption": "5 · Все окна + проба браузера",
     "hint": "Режим 2 плюс диагностика встроенного Chrome: попытка поставить "
             "флаг на его окно (ждём отказ — чужой процесс), чтение флага и "
             "проверка, наследуется ли он от нашего окна. Отчёт — в журнале и "
             "в окне сообщения."},
)

#: Режимы, которые действительно прячут окна.
HIDING_MODES = frozenset({MODE_MAIN, MODE_ALL, MODE_ALL_POPUPS, MODE_BLACKBOX,
                          MODE_BROWSER_PROBE})

#: Режимы, в которых попапы и тултипы тоже флагуются.
POPUP_MODES = frozenset({MODE_ALL_POPUPS, MODE_BLACKBOX})


def mode_ids() -> list:
    return [mode["id"] for mode in MODES]


def mode_by_id(mode_id) -> dict:
    """Словарь режима; неизвестный номер считается «выключено»."""
    try:
        wanted = int(mode_id or 0)
    except (TypeError, ValueError):
        wanted = MODE_OFF
    for mode in MODES:
        if mode["id"] == wanted:
            return mode
    return MODES[0]


def normalise_mode(value) -> int:
    """Значение из config/списка в номер режима (мусор → 0)."""
    return int(mode_by_id(value)["id"])


def next_mode_id(mode_id) -> int:
    """Следующий режим по кругу (для хоткея)."""
    ids = mode_ids()
    current = normalise_mode(mode_id)
    index = ids.index(current) if current in ids else 0
    return ids[(index + 1) % len(ids)]


def mode_caption(mode_id) -> str:
    return str(mode_by_id(mode_id)["caption"])


def mode_hint(mode_id) -> str:
    return str(mode_by_id(mode_id)["hint"])


def includes_popups(mode_id) -> bool:
    return normalise_mode(mode_id) in POPUP_MODES


def wants_hide(mode_id) -> bool:
    return normalise_mode(mode_id) in HIDING_MODES


def wants_probe(mode_id) -> bool:
    return normalise_mode(mode_id) == MODE_BROWSER_PROBE


def affinity_for_mode(mode_id) -> int:
    """Какой флаг ставить в этом режиме (0 — ничего не ставить)."""
    mode = normalise_mode(mode_id)
    if mode == MODE_OFF:
        return WDA_NONE
    if mode == MODE_BLACKBOX:
        return WDA_MONITOR
    return WDA_EXCLUDEFROMCAPTURE


#: Предупреждение, которое GUI показывает рядом с переключателем.
NVIDIA_WARNING = (
    "NVIDIA App при включённом «Desktop capture» может остановить запись и "
    "показать «приложение блокирует запись рабочего стола»: она считает любое "
    "окно с флагом исключения защищённым контентом. Для записи игры через "
    "NVIDIA используйте «Desktop capture: OFF» — тогда окон клиента в кадре "
    "нет и без этого режима."
)


# --------------------------------------------------------------------------- #
#  Сведения об ОС
# --------------------------------------------------------------------------- #

def windows_build() -> int:
    """Номер сборки Windows (0 — не Windows или не определить)."""
    if not IS_WINDOWS:
        return 0
    try:
        return int(sys.getwindowsversion().build or 0)
    except Exception:
        return 0


def supports_exclude(build: int | None = None) -> bool:
    """Поддерживает ли ОС исключение из захвата (а не чёрный прямоугольник)."""
    number = windows_build() if build is None else int(build or 0)
    return bool(number) and number >= MIN_BUILD_EXCLUDE


def resolve_affinity(mode_id, build: int | None = None) -> tuple:
    """(флаг, примечание) с откатом на WDA_MONITOR для старых Windows."""
    wanted = affinity_for_mode(mode_id)
    if wanted == WDA_EXCLUDEFROMCAPTURE and not supports_exclude(build):
        return WDA_MONITOR, FALLBACK_NOTE
    return wanted, ""


def environment() -> dict:
    """Сводка окружения для отчёта и журнала."""
    build = windows_build()
    return {
        "windows": IS_WINDOWS,
        "build": build,
        "supports_exclude": supports_exclude(build),
        "affinity_api": bool(_user32() is not None),
    }


# --------------------------------------------------------------------------- #
#  Обёртки Win32
# --------------------------------------------------------------------------- #

_USER32 = None
_USER32_TRIED = False


def _user32():
    """user32 с настроенными прототипами (кэшируется; None — не Windows)."""
    global _USER32, _USER32_TRIED
    if _USER32_TRIED:
        return _USER32
    _USER32_TRIED = True
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND,
                                                    ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                         ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        _USER32 = user32
    except Exception:
        _USER32 = None
        _diag("capture.user32_failed")
    return _USER32


def _last_error() -> int:
    try:
        import ctypes
        return int(ctypes.get_last_error() or 0)
    except Exception:
        return 0


def error_text(code: int) -> str:
    return ERROR_NAMES.get(int(code or 0), f"GetLastError={int(code or 0)}")


def set_affinity(hwnd, affinity) -> tuple:
    """(получилось, код ошибки). Вне Windows — (False, 0)."""
    user32 = _user32()
    target = int(hwnd or 0)
    if user32 is None or not target:
        return False, 0
    try:
        import ctypes
        ok = bool(user32.SetWindowDisplayAffinity(wintypes.HWND(target),
                                                 wintypes.DWORD(int(affinity))))
        code = 0 if ok else _last_error()
        _remember(target, int(affinity))
        return ok, code
    except Exception:
        _diag("capture.set_exception", hwnd=target)
        return False, _last_error()


def get_affinity(hwnd):
    """Текущий флаг окна (None — не удалось прочитать)."""
    user32 = _user32()
    target = int(hwnd or 0)
    if user32 is None or not target:
        return None
    try:
        import ctypes
        value = wintypes.DWORD(0)
        ok = bool(user32.GetWindowDisplayAffinity(wintypes.HWND(target),
                                                 ctypes.byref(value)))
        return int(value.value) if ok else None
    except Exception:
        return None


def is_visible(hwnd) -> bool:
    user32 = _user32()
    target = int(hwnd or 0)
    if user32 is None or not target:
        return False
    try:
        return bool(user32.IsWindowVisible(wintypes.HWND(target)))
    except Exception:
        return False


def root_hwnd(hwnd) -> int:
    """Корневое окно верхнего уровня для данного HWND (0 — не определить)."""
    user32 = _user32()
    target = int(hwnd or 0)
    if user32 is None or not target:
        return 0
    try:
        return int(user32.GetAncestor(wintypes.HWND(target), GA_ROOT) or 0)
    except Exception:
        return 0


def is_top_level(hwnd) -> bool:
    target = int(hwnd or 0)
    if not target:
        return False
    root = root_hwnd(target)
    return bool(root) and root == target


def class_name(hwnd) -> str:
    user32 = _user32()
    target = int(hwnd or 0)
    if user32 is None or not target:
        return ""
    try:
        import ctypes
        buffer = ctypes.create_unicode_buffer(256)
        length = int(user32.GetClassNameW(wintypes.HWND(target), buffer, 256) or 0)
        return buffer.value[:length] if length else ""
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
#  Реестр помеченных окон (чтобы уметь снять флаг и не плодить «защищённые»
#  невидимые окна — по наблюдениям, NVIDIA реагирует и на скрытые)
# --------------------------------------------------------------------------- #

_FLAGGED: dict = {}


def flagged_hwnds() -> list:
    return sorted(int(hwnd) for hwnd in _FLAGGED)


def _remember(hwnd, affinity) -> None:
    if not hwnd:
        return
    if int(affinity) == WDA_NONE:
        _FLAGGED.pop(int(hwnd), None)
    else:
        _FLAGGED[int(hwnd)] = int(affinity)


def clear_hwnd(hwnd) -> tuple:
    """Снять флаг с одного окна (при скрытии/закрытии)."""
    return set_affinity(hwnd, WDA_NONE)


def clear_all(log=None) -> dict:
    """Снять флаг со всех помеченных окон и со всех видимых окон приложения."""
    targets = set(flagged_hwnds())
    try:
        targets |= set(qt_top_level_hwnds(include_popups=True))
    except Exception:
        pass
    summary = apply_affinity(sorted(targets), WDA_NONE)
    summary["mode"] = MODE_OFF
    _diag("capture.cleared", windows=summary["requested"], ok=summary["ok"],
          failed=len(summary["failed"]))
    return summary


# --------------------------------------------------------------------------- #
#  Применение режима
# --------------------------------------------------------------------------- #

def apply_affinity(hwnds, affinity) -> dict:
    """Ставит один флаг на список HWND; возвращает сводку."""
    requested = [int(hwnd) for hwnd in (hwnds or []) if int(hwnd or 0)]
    ok = 0
    failed: list = []
    for hwnd in requested:
        done, code = set_affinity(hwnd, affinity)
        if done:
            ok += 1
        else:
            failed.append({"hwnd": hwnd, "error": int(code or 0),
                           "error_text": error_text(code),
                           "class": class_name(hwnd)})
    return {"requested": len(requested), "ok": ok, "failed": failed,
            "affinity": int(affinity),
            "affinity_name": AFFINITY_NAMES.get(int(affinity), str(affinity))}


def targets_for_mode(mode_id, main_hwnd, include_popups: bool | None = None) -> list:
    """Какие HWND нужно пометить в этом режиме."""
    mode = normalise_mode(mode_id)
    if mode == MODE_OFF:
        return []
    if mode == MODE_MAIN:
        return [int(main_hwnd or 0)] if int(main_hwnd or 0) else []
    popups = includes_popups(mode) if include_popups is None else bool(include_popups)
    return qt_top_level_hwnds(include_popups=popups)


def probe_browser(browser_hwnd, main_hwnd, mode_id=MODE_ALL) -> dict:
    """Диагностика встроенного браузера (режим 5, решение `inherit_only`).

    Что проверяем и зачем:

    * прямой вызов на HWND браузера обязан упасть — окно принадлежит другому
      процессу и после `SetParent` перестало быть окном верхнего уровня;
      фиксируем код ошибки, чтобы в отчёте было видно «нельзя», а не «не
      получилось случайно»;
    * читаем флаг у браузера и у нашего главного окна: если у главного стоит
      исключение, а у браузера читается то же значение (или окно отсутствует в
      записи) — значит наследование от родителя работает;
    * проверяем родительство (`GetAncestor(GA_ROOT)`): браузер должен
      указывать на наше главное окно — иначе он вообще не встроен и разговор о
      наследовании бессмысленен.
    """
    browser = int(browser_hwnd or 0)
    main = int(main_hwnd or 0)
    result = {
        "mode": normalise_mode(mode_id),
        "browser_hwnd": browser,
        "main_hwnd": main,
        "browser_class": class_name(browser) if browser else "",
        "browser_visible": is_visible(browser) if browser else False,
        "browser_root": root_hwnd(browser) if browser else 0,
        "browser_is_child_of_main": bool(browser and main and
                                        root_hwnd(browser) == main),
        "browser_is_top_level": is_top_level(browser) if browser else False,
        "main_affinity": get_affinity(main),
        "browser_affinity_before": get_affinity(browser) if browser else None,
        "direct_set_ok": False,
        "direct_set_error": 0,
        "direct_set_error_text": "",
        "browser_affinity_after": None,
        "verdict": "",
        "checked_at": time.strftime("%d.%m.%Y %H:%M:%S"),
    }
    if not browser:
        result["verdict"] = ("Браузер ещё не запущен или не встроен: HWND нет. "
                             "Откройте страницу ИИ и повторите пробу.")
        return result

    ok, code = set_affinity(browser, WDA_EXCLUDEFROMCAPTURE)
    result["direct_set_ok"] = bool(ok)
    result["direct_set_error"] = int(code or 0)
    result["direct_set_error_text"] = error_text(code)
    result["browser_affinity_after"] = get_affinity(browser)

    if ok:
        result["verdict"] = (
            "Неожиданно: прямой вызов на окне браузера ПРОШЁЛ. Значит, окно "
            "браузера в этой сборке считается своим/верхнеуровневым — его "
            "можно скрывать напрямую (проверить на записи).")
    elif result["main_affinity"] in (WDA_EXCLUDEFROMCAPTURE, WDA_MONITOR):
        result["verdict"] = (
            "Прямой вызов на окне браузера отклонён "
            f"({result['direct_set_error_text']}) — как и ожидает "
            "документация: чужой процесс и дочернее окно. Флаг на главном окне "
            f"стоит ({AFFINITY_NAMES.get(result['main_affinity'])}), "
            "родительство подтверждено: "
            f"{result['browser_is_child_of_main']}. Дальше решает только "
            "запись: включите запись экрана и посмотрите, видно ли содержимое "
            "браузера. Если видно — наследование не работает, и нужны "
            "варианты B2/B3/B4 из исследования.")
    else:
        result["verdict"] = (
            "Прямой вызов отклонён "
            f"({result['direct_set_error_text']}), а на главном окне флага "
            "нет. Включите режим 2 или 5 и повторите пробу, затем снимите "
            "запись экрана и сравните.")
    return result


def apply_mode(mode_id, main_hwnd, browser_hwnd=0, previous_mode=None) -> dict:
    """Главная точка входа: применить режим и вернуть полный отчёт (словарь)."""
    mode = normalise_mode(mode_id)
    state: dict = {
        "mode": mode,
        "caption": mode_caption(mode),
        "hint": mode_hint(mode),
        "environment": environment(),
        "applied": None,
        "cleared": None,
        "probe": None,
        "warning": NVIDIA_WARNING if mode != MODE_OFF else "",
        "at": time.strftime("%d.%m.%Y %H:%M:%S"),
    }
    if not IS_WINDOWS:
        state["note"] = "Не Windows: вызовы недоступны, режим не применяется."
        _diag("capture.skipped", reason="not_windows", mode=mode)
        return state

    if mode == MODE_OFF:
        state["cleared"] = clear_all()
        state["note"] = "Флаг снят со всех окон."
        return state

    affinity, note = resolve_affinity(mode)
    state["affinity"] = int(affinity)
    state["affinity_name"] = AFFINITY_NAMES.get(int(affinity), str(affinity))
    if note:
        state["note"] = note

    targets = targets_for_mode(mode, main_hwnd)
    state["applied"] = apply_affinity(targets, affinity)

    # Окна, помеченные прежним режимом, но не попавшие в новый список,
    # освобождаем: иначе скрытое окно продолжает считаться «защищённым».
    stale = [hwnd for hwnd in flagged_hwnds() if hwnd not in set(targets)]
    if stale:
        state["cleared"] = apply_affinity(stale, WDA_NONE)

    if wants_probe(mode):
        state["probe"] = probe_browser(browser_hwnd, main_hwnd, mode)

    _diag("capture.applied", mode=mode, affinity=state["affinity_name"],
          windows=state["applied"]["requested"], ok=state["applied"]["ok"],
          failed=len(state["applied"]["failed"]),
          cleared=len((state.get("cleared") or {}).get("requested") or []),
          probe=bool(state["probe"]))
    return state


def report_lines(state: dict) -> list:
    """Человеческий отчёт по результату применения режима (для окна и файла)."""
    lines = [f"Режим: {state.get('caption')}",
             f"Время: {state.get('at')}"]
    env = state.get("environment") or {}
    lines.append("Окружение: Windows build %s, исключение из захвата %s"
                 % (env.get("build") or "не определён",
                    "поддерживается" if env.get("supports_exclude")
                    else "НЕ поддерживается (будет чёрный прямоугольник)"))
    if state.get("note"):
        lines.append(f"Примечание: {state['note']}")
    applied = state.get("applied")
    if applied:
        lines.append("Помечено окон: %d из %d (флаг %s)"
                     % (applied.get("ok", 0), applied.get("requested", 0),
                        applied.get("affinity_name")))
        for item in (applied.get("failed") or [])[:8]:
            lines.append("  отказ: HWND %s (%s) — %s"
                         % (item.get("hwnd"), item.get("class") or "класс?",
                            item.get("error_text")))
    cleared = state.get("cleared")
    if cleared and cleared.get("requested"):
        lines.append("Снято с окон: %d" % cleared.get("ok", 0))
    probe = state.get("probe")
    if probe:
        lines.append("Проба браузера:")
        lines.append("  HWND браузера: %s (класс %s, видимость %s)"
                     % (probe.get("browser_hwnd"),
                        probe.get("browser_class") or "?",
                        "да" if probe.get("browser_visible") else "нет"))
        lines.append("  встроен в наше окно: %s; окно верхнего уровня: %s"
                     % ("да" if probe.get("browser_is_child_of_main") else "нет",
                        "да" if probe.get("browser_is_top_level") else "нет"))
        lines.append("  флаг главного окна: %s"
                     % AFFINITY_NAMES.get(probe.get("main_affinity"),
                                          str(probe.get("main_affinity"))))
        lines.append("  прямой вызов на окне браузера: %s (%s)"
                     % ("прошёл" if probe.get("direct_set_ok") else "отклонён",
                        probe.get("direct_set_error_text")))
        lines.append(f"  вывод: {probe.get('verdict')}")
    if state.get("warning"):
        lines.append("")
        lines.append(state["warning"])
    return lines


def report_text(state: dict) -> str:
    return "\n".join(report_lines(state))


# --------------------------------------------------------------------------- #
#  Qt-часть (импорт отложенный: модуль обязан работать и без PyQt6 — тесты)
# --------------------------------------------------------------------------- #

def _qt():
    try:
        from PyQt6.QtCore import QEvent, QObject          # noqa: F401
        from PyQt6.QtWidgets import QApplication           # noqa: F401
        return QEvent, QObject, QApplication
    except Exception:
        return None, None, None


def _popup_types():
    """Типы окон, которые считаются попапами (тултипы, списки, меню)."""
    try:
        from PyQt6.QtCore import Qt
        return {Qt.WindowType.Popup, Qt.WindowType.ToolTip,
                Qt.WindowType.Tool | Qt.WindowType.Popup,
                Qt.WindowType.SplashScreen}
    except Exception:
        return set()


def qt_top_level_hwnds(include_popups: bool = False) -> list:
    """HWND всех ВИДИМЫХ окон верхнего уровня нашего процесса.

    Только видимые: невидимое окно с флагом тоже считается «защищённым
    контентом» и может блокировать запись NVIDIA, а пользы от него ноль.
    `winId()` вызывается лишь у уже показанных окон, поэтому новых native-окон
    не появляется.
    """
    _qevent, _qobject, QApplication = _qt()
    if QApplication is None:
        return []
    app = QApplication.instance()
    if app is None:
        return []
    popups = _popup_types()
    hwnds: list = []
    for widget in list(app.topLevelWidgets()):
        try:
            if not widget.isWindow() or not widget.isVisible():
                continue
            if not include_popups and widget.windowType() in popups:
                continue
            hwnd = int(widget.winId() or 0)
        except Exception:
            continue
        if hwnd:
            hwnds.append(hwnd)
    # Главное окно — первым: его HWND полезно видеть в отчёте первым.
    seen = set()
    unique = []
    for hwnd in hwnds:
        if hwnd not in seen:
            seen.add(hwnd)
            unique.append(hwnd)
    return unique


def install_filter(provider, app=None):
    """Прежнее имя `install_qt_filter` (оставлено для совместимости).

    Qt принимает фильтром событий только QObject, поэтому «голый»
    `GuardFilter` сюда не годится: он хранит лишь логику выбора окна и флага
    (и используется тестами без PyQt6). Настоящий QObject-фильтр создаёт
    `make_filter_class()`, а ставит его `install_qt_filter()`.
    """
    return install_qt_filter(provider, app)


class GuardFilter:
    """Фильтр событий Qt: показать окно — поставить флаг, скрыть — снять.

    Класс объявлен без наследования от QObject на уровне модуля, чтобы
    `import capture_guard` работал и без PyQt6 (тесты запускаются на Linux).
    Настоящий QObject создаётся в `make_filter_class()`.
    """

    def __init__(self, provider):
        self.provider = provider
        self.last: dict = {}

    def state(self) -> tuple:
        try:
            mode, main_hwnd, browser_hwnd = self.provider()
            return normalise_mode(mode), int(main_hwnd or 0), int(browser_hwnd or 0)
        except Exception:
            return MODE_OFF, 0, 0

    def handle_show(self, widget) -> None:
        mode, main_hwnd, browser_hwnd = self.state()
        if not wants_hide(mode):
            return
        try:
            if not widget.isWindow() or not widget.isVisible():
                return
            if not includes_popups(mode) and widget.windowType() in _popup_types():
                return
            hwnd = int(widget.winId() or 0)
        except Exception:
            return
        if not hwnd:
            return
        if mode == MODE_MAIN and hwnd != int(main_hwnd or 0):
            return
        affinity, _note = resolve_affinity(mode)
        ok, code = set_affinity(hwnd, affinity)
        self.last = {"hwnd": hwnd, "ok": ok, "error": code, "mode": mode}
        _diag("capture.window_shown", hwnd=hwnd, mode=mode, ok=bool(ok),
              error=int(code or 0), **{"class": widget.__class__.__name__})

    def handle_hide(self, widget) -> None:
        try:
            if not widget.isWindow():
                return
            hwnd = int(widget.winId() or 0)
        except Exception:
            return
        if not hwnd:
            return
        ok, code = clear_hwnd(hwnd)
        _diag("capture.window_hidden", hwnd=hwnd, ok=bool(ok),
              error=int(code or 0))


def make_filter_class():
    """Настоящий QObject-фильтр (создаётся только при доступном PyQt6)."""
    _qevent, QObject, _qapp = _qt()
    if QObject is None:
        return None

    class _Filter(QObject):
        def __init__(self, provider):
            super().__init__()
            self._guard = GuardFilter(provider)

        @property
        def guard(self):
            return self._guard

        def eventFilter(self, obj, event):        # noqa: N802 (имя Qt)
            try:
                from PyQt6.QtCore import QEvent
                kind = event.type()
                if kind == QEvent.Type.Show:
                    self._guard.handle_show(obj)
                elif kind == QEvent.Type.Hide:
                    self._guard.handle_hide(obj)
            except Exception:
                _diag("capture.filter_exception")
            return False

    return _Filter


def install_qt_filter(provider, app=None):
    """`install_filter`, но с настоящим QObject-классом."""
    filter_class = make_filter_class()
    if filter_class is None:
        return None
    try:
        from PyQt6.QtWidgets import QApplication
    except Exception:
        return None
    target = app or QApplication.instance()
    if target is None:
        return None
    guard = filter_class(provider)
    try:
        target.installEventFilter(guard)
    except Exception:
        _diag("capture.filter_failed")
        return None
    return guard


# --------------------------------------------------------------------------- #
#  Журнал
# --------------------------------------------------------------------------- #

def _diag(event: str, **fields):
    """Пишет событие в существующий контур диагностики (если он доступен)."""
    try:
        import diagnostics as diag
        diag.event(event, **fields)
    except Exception:
        pass


def save_report(state: dict, folder=None):
    """Сохраняет отчёт рядом с журналом (для режима 5 и для разбора выгрузок)."""
    try:
        from pathlib import Path
        target = Path(folder) if folder else None
        if target is None:
            try:
                import diagnostics as diag
                directory = getattr(diag, "directory", None)
                target = Path(directory()) if callable(directory) else None
            except Exception:
                target = None
        if target is None:
            return ""
        target.mkdir(parents=True, exist_ok=True)
        path = target / "capture-probe.txt"
        path.write_text(report_text(state) + "\n", encoding="utf-8")
        _diag("capture.report_saved", path=str(path))
        return str(path)
    except Exception:
        _diag("capture.report_failed")
        return ""
