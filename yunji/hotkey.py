"""Windows 全局热键（RegisterHotKey + Qt 原生事件过滤）。

只在 Windows 上生效；其他平台 register() 直接返回 False，程序仍可正常使用。
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PyQt5.QtCore import QAbstractNativeEventFilter

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS = {
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "ALT": MOD_ALT,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "META": MOD_WIN,
    "CMD": MOD_WIN,
}

_SPECIAL_KEYS = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
}
_SPECIAL_KEYS.update({f"F{index}": 0x70 + index - 1 for index in range(1, 25)})


def parse_hotkey(spec: str) -> tuple[int, int]:
    """把 "Ctrl+Alt+Space" 解析成 (修饰键, 虚拟键码)。"""
    parts = [part.strip().upper() for part in (spec or "").split("+") if part.strip()]
    if not parts:
        raise ValueError("快捷键表达式为空")
    key = parts[-1]
    modifiers = 0
    for part in parts[:-1]:
        if part not in _MODIFIERS:
            raise ValueError(f"不认识的修饰键：{part}")
        modifiers |= _MODIFIERS[part]
    if key in _SPECIAL_KEYS:
        virtual_key = _SPECIAL_KEYS[key]
    elif len(key) == 1 and key.isalnum():
        virtual_key = ord(key)
    else:
        raise ValueError(f"不认识的按键：{key}")
    return modifiers | MOD_NOREPEAT, virtual_key


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt 命名
        try:
            address = int(message)
        except (TypeError, ValueError):
            return False, 0
        if not address:
            return False, 0
        try:
            msg = wintypes.MSG.from_address(address)
        except (ValueError, OSError):
            return False, 0
        if msg.message == WM_HOTKEY and msg.wParam == self.owner.hotkey_id:
            self.owner.callback()
            return True, 0
        return False, 0


class GlobalHotkey:
    """注册一个系统级快捷键，触发时执行 callback。"""

    hotkey_id = 1

    def __init__(self, callback, spec: str = "Ctrl+Alt+Space"):
        self.callback = callback
        self.spec = spec
        self.registered = False
        self._filter = None
        self._app = None

    def register(self, app=None) -> bool:
        if sys.platform != "win32":
            return False
        self._app = app
        try:
            modifiers, virtual_key = parse_hotkey(self.spec)
        except ValueError:
            return False
        try:
            user32 = ctypes.windll.user32
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            user32.RegisterHotKey.restype = wintypes.BOOL
            ok = user32.RegisterHotKey(None, self.hotkey_id, modifiers, virtual_key)
        except (OSError, AttributeError):
            return False
        if not ok:
            return False
        self.registered = True
        if app is not None:
            self._filter = _HotkeyFilter(self)
            app.installNativeEventFilter(self._filter)
        return True

    def unregister(self) -> None:
        if not self.registered:
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(None, self.hotkey_id)
        except (OSError, AttributeError):
            pass
        if self._app is not None and self._filter is not None:
            self._app.removeNativeEventFilter(self._filter)
        self.registered = False
