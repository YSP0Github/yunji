"""文件后缀 → 语法高亮语言。纯逻辑，方便测试。"""

from __future__ import annotations

import re

EXTENSION_LANGUAGES = {
    ".py": "python",
    ".pyw": "python",
    ".pyi": "python",
    ".json": "json",
    ".jsonl": "json",
    ".ndjson": "json",
    ".sql": "sql",
    ".md": "markdown",
    ".markdown": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".ini": "ini",
    ".cfg": "ini",
    ".toml": "ini",
    ".conf": "ini",
    ".log": "log",
    ".out": "log",
    ".err": "log",
}


def suffix_of(path) -> str:
    if not path:
        return ""
    match = re.search(r"(\.[^./\\]+)$", str(path))
    return match.group(1).lower() if match else ""


def language_for_path(path) -> str | None:
    """按后缀判断该用哪种高亮，认不出来就返回 None（纯文本）。"""
    return EXTENSION_LANGUAGES.get(suffix_of(path))
