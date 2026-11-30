"""内容类型识别。

纯 Python 实现，不依赖 Qt，方便单元测试。识别结果用于两件事：
1. 界面上告诉用户"你粘的是什么"；
2. 决定动作栏里默认推荐哪个转换。
"""

from __future__ import annotations

import ast
import base64
import binascii
import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime

KIND_LABELS = {
    "empty": "空",
    "json": "JSON",
    "json_broken": "JSON（待修复）",
    "jsonl": "JSON Lines",
    "python_literal": "Python 字面量",
    "jwt": "JWT",
    "url": "URL",
    "url_list": "URL 列表",
    "timestamp": "时间戳",
    "datetime": "日期时间",
    "base64": "Base64",
    "sql": "SQL",
    "color": "颜色",
    "uuid": "UUID",
    "markdown_table": "Markdown 表格",
    "csv": "表格数据",
    "numbers": "数字列表",
    "text": "纯文本",
}

# 这些类型在输出区使用语法高亮
KIND_LANGUAGES = {
    "json": "json",
    "jsonl": "json",
    "python_literal": "python",
    "sql": "sql",
}


@dataclass(frozen=True)
class Detection:
    kind: str
    note: str = ""
    confidence: float = 1.0
    meta: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)


_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_FUNC_COLOR_RE = re.compile(r"(?:rgba?|hsla?)\([0-9.,%\s/]+\)", re.I)
_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_URL_RE = re.compile(r"https?://[^\s]+")
_DATETIME_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"
    r"(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?"
    r"(?:Z|[+-]\d{2}:?\d{2})?"
)
_SQL_LEAD = {
    "SELECT", "WITH", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER",
    "DROP", "REPLACE", "MERGE", "TRUNCATE", "EXPLAIN",
}
_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_B64_RE = re.compile(r"[A-Za-z0-9+/]+={0,2}")

# 合理的 Unix 时间范围：2000-01-01 ~ 2100-01-01
_TS_MIN = 946684800
_TS_MAX = 4102444800


def _b64url_json(segment: str):
    padded = segment + "=" * (-len(segment) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        return json.loads(raw.decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None


def _json_note(obj) -> str:
    if isinstance(obj, dict):
        return f"对象 · {len(obj)} 个键"
    if isinstance(obj, list):
        return f"数组 · {len(obj)} 项"
    return ""


def _is_plausible_timestamp(text: str) -> bool:
    if not text.isdigit():
        return False
    if len(text) == 10:
        return _TS_MIN <= int(text) <= _TS_MAX
    if len(text) == 13:
        return _TS_MIN <= int(text) // 1000 <= _TS_MAX
    return False


def _looks_like_base64(text: str) -> bool:
    body = re.sub(r"\s+", "", text)
    if len(body) < 8 or len(body) % 4 != 0:
        return False
    if not _B64_RE.fullmatch(body):
        return False
    # 纯小写单词（如 "test"）也能通过字符集校验，用可打印率兜底
    if not re.search(r"[+/=0-9A-Z]", body):
        return False
    try:
        raw = base64.b64decode(body, validate=True)
    except (ValueError, binascii.Error):
        return False
    if not raw:
        return False
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
    return len(decoded) > 0 and printable / len(decoded) > 0.9


def _detect_table(text: str):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    for delimiter in (",", "\t", ";", "|"):
        if delimiter not in text:
            continue
        try:
            rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        except csv.Error:
            continue
        rows = [row for row in rows if any(cell.strip() for cell in row)]
        if len(rows) < 2:
            continue
        widths = {len(row) for row in rows}
        if len(widths) == 1 and len(rows[0]) >= 2:
            return rows, delimiter
    return None


def _detect_markdown_table(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    if lines[0].count("|") < 2:
        return False
    return re.fullmatch(r"[\s|:\-]+", lines[1]) is not None


def detect(text: str) -> Detection:
    """识别文本类型，返回带说明的 Detection。"""
    raw = text or ""
    stripped = raw.strip()

    if not stripped:
        return Detection("empty", "粘贴或抓取内容后再加工")

    line_count = len(raw.splitlines())

    # JWT：三段 base64url，前两段能解出 JSON
    parts = stripped.split(".")
    if len(parts) == 3 and all(re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts):
        header = _b64url_json(parts[0])
        payload = _b64url_json(parts[1])
        if isinstance(header, dict) and isinstance(payload, dict):
            return Detection(
                "jwt",
                f"{header.get('alg', '未知算法')} · {len(payload)} 个声明",
                0.98,
                {"header": header, "payload": payload},
            )

    if _HEX_RE.fullmatch(stripped) or _FUNC_COLOR_RE.fullmatch(stripped):
        return Detection("color", "可直接转换 HEX / RGB / HSL", 0.95, {"value": stripped})

    if _UUID_RE.fullmatch(stripped):
        return Detection("uuid", "标准 UUID v4 格式", 0.9)

    # JSON：只认结构化的对象/数组，避免把单个数字当 JSON
    if stripped[0] in "[{":
        try:
            obj = json.loads(stripped)
        except ValueError:
            obj = None
        if isinstance(obj, (dict, list)):
            return Detection("json", _json_note(obj), 0.97, {"obj": obj})

        lines = [line for line in stripped.splitlines() if line.strip()]
        if len(lines) >= 2 and all(line.lstrip()[:1] in "[{" for line in lines):
            try:
                parsed = [json.loads(line) for line in lines]
            except ValueError:
                parsed = None
            if parsed:
                return Detection("jsonl", f"{len(parsed)} 行，逐行 JSON", 0.92, {"rows": parsed})

        try:
            literal = ast.literal_eval(stripped)
        except (ValueError, SyntaxError):
            literal = None
        if isinstance(literal, (dict, list, tuple, set)):
            return Detection(
                "python_literal",
                "Python 写法（单引号 / True / None）",
                0.9,
                {"obj": literal},
            )

        if stripped[0] in "[{":
            return Detection("json_broken", "以括号开头，但 JSON 解析不通过", 0.5)

    match = re.match(r"\s*(?:(?:--[^\n]*|/\*.*?\*/)\s*)*([A-Za-z]+)", stripped, re.S)
    if match and match.group(1).upper() in _SQL_LEAD:
        return Detection("sql", "检测到 SQL 语句", 0.85)

    if _URL_RE.fullmatch(stripped):
        return Detection("url", "单个链接", 0.95, {"value": stripped})
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    if len(lines) >= 2 and all(_URL_RE.fullmatch(line) for line in lines):
        return Detection("url_list", f"{len(lines)} 个链接", 0.9)

    if _is_plausible_timestamp(stripped):
        unit = "秒" if len(stripped) == 10 else "毫秒"
        return Detection("timestamp", f"Unix 时间戳 · {unit}", 0.9, {"unit": unit})

    if _DATETIME_RE.fullmatch(stripped):
        try:
            datetime.fromisoformat(stripped.replace("Z", "+00:00").replace(" ", "T", 1))
        except ValueError:
            pass
        else:
            return Detection("datetime", "ISO 8601 日期时间", 0.85)

    if _looks_like_base64(stripped):
        return Detection("base64", "可解码的 Base64", 0.75)

    if _detect_markdown_table(stripped):
        return Detection("markdown_table", "含表头的 Markdown 表格", 0.85)

    table = _detect_table(stripped)
    if table:
        rows, delimiter = table
        name = {"\t": "Tab", ",": "逗号", ";": "分号", "|": "竖线"}[delimiter]
        return Detection(
            "csv",
            f"{len(rows)} 行 × {len(rows[0])} 列 · 分隔符{name}",
            0.8,
            {"rows": rows, "delimiter": delimiter},
        )

    tokens = stripped.split()
    if len(tokens) >= 3 and all(_NUMBER_RE.fullmatch(token) for token in tokens):
        return Detection("numbers", f"{len(tokens)} 个数字", 0.7)

    return Detection("text", f"{len(raw)} 字符 · {line_count} 行", 0.4)
