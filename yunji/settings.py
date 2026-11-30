"""本地配置与历史记录的持久化。"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

APP_DIR_NAME = "Yunji"

DEFAULTS = {
    "theme": "dark",
    "always_on_top": False,
    "hide_after_copy": False,
    "auto_grab": True,
    "hotkey": "Ctrl+Alt+Space",
    "window": None,
    "splitter": None,
    "drawer_open": False,
    "history_limit": 40,
}


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    path = root / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


class Settings:
    """极简配置对象：像字典一样读写，退出时落盘。"""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_dir() / "settings.json"
        self.data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
        except (OSError, ValueError):
            return
        if isinstance(stored, dict):
            for key, value in stored.items():
                if key in DEFAULTS:
                    self.data[key] = value

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def get(self, key: str, default=None):
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self.data[key] = value


class History:
    """最近若干次加工的输入/输出，方便找回上一次的结果。"""

    def __init__(self, path: Path | None = None, limit: int = 40):
        self.path = Path(path) if path else config_dir() / "history.json"
        self.limit = limit
        self.items: list[dict] = []
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
        except (OSError, ValueError):
            return
        if isinstance(stored, list):
            self.items = [item for item in stored if isinstance(item, dict)][: self.limit]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.items, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def add(self, kind: str, action: str, text_in: str, text_out: str) -> None:
        preview = " ".join((text_in or "").strip().split())[:80]
        self.items.insert(
            0,
            {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "kind": kind,
                "action": action,
                "preview": preview,
                "input": text_in[:20000],
                "output": text_out[:20000],
            },
        )
        del self.items[self.limit:]
        self.save()

    def clear(self) -> None:
        self.items.clear()
        self.save()
