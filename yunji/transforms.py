"""文本加工动作。

每个动作都是纯函数 ``str -> str``，不碰 Qt，便于单独测试；
``ACTIONS`` 是界面上动作栏的唯一数据源。
"""

from __future__ import annotations

import ast
import base64
import binascii
import colorsys
import csv
import io
import json
import pprint
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Sequence
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    group: str
    func: Callable[[str], str]
    kinds: tuple = ()          # 空元组表示通用动作，任何类型都能用
    tip: str = ""


# ---------------------------------------------------------------- 工具函数


def display_width(text: str) -> int:
    """按终端显示宽度计算字符串长度（中文算 2）。"""
    width = 0
    for char in text:
        width += 2 if unicodedata.east_asian_width(char) in "WF" else 1
    return width


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - display_width(text))


def _require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _load_json(text: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ValueError(f"JSON 解析失败：{exc}") from exc


def _dump(obj) -> str:
    return json.dumps(obj, indent=4, ensure_ascii=False)


# ---------------------------------------------------------------- JSON


def json_pretty(text: str) -> str:
    return _dump(_load_json(text))


def json_minify(text: str) -> str:
    return json.dumps(_load_json(text), separators=(",", ":"), ensure_ascii=False)


def json_sort_keys(text: str) -> str:
    return json.dumps(_load_json(text), indent=4, ensure_ascii=False, sort_keys=True)


def _to_python_literal(obj, level: int = 0) -> str:
    pad = "    " * level
    inner = "    " * (level + 1)
    if obj is True:
        return "True"
    if obj is False:
        return "False"
    if obj is None:
        return "None"
    if isinstance(obj, str):
        return repr(obj)
    if isinstance(obj, (int, float)):
        return repr(obj)
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        items = [
            f"{inner}{_key_repr(key)}: {_to_python_literal(value, level + 1)}"
            for key, value in obj.items()
        ]
        return "{\n" + ",\n".join(items) + f"\n{pad}}}"
    if isinstance(obj, (list, tuple)):
        if not obj:
            return "[]"
        items = [f"{inner}{_to_python_literal(item, level + 1)}" for item in obj]
        return "[\n" + ",\n".join(items) + f"\n{pad}]"
    return repr(obj)


def _key_repr(key) -> str:
    return repr(key) if not isinstance(key, str) else (key if key.isidentifier() else repr(key))


def json_to_python(text: str) -> str:
    obj = _load_json(text)
    _require(isinstance(obj, (dict, list)), "只支持对象或数组")
    return _to_python_literal(obj)


def _flatten_rows(obj) -> list[dict]:
    if isinstance(obj, list) and obj and all(isinstance(item, dict) for item in obj):
        fields: list[str] = []
        for item in obj:
            for key in item:
                if key not in fields:
                    fields.append(key)
        return [{key: item.get(key, "") for key in fields} for item in obj]
    if isinstance(obj, dict):
        if all(not isinstance(value, (dict, list)) for value in obj.values()):
            return [{"key": key, "value": value} for key, value in obj.items()]
        columns = [key for key, value in obj.items() if isinstance(value, list)]
        if columns and len({len(obj[column]) for column in columns}) == 1:
            length = len(obj[columns[0]])
            return [
                {column: (obj[column][index] if column in columns else "") for column in obj}
                for index in range(length)
            ]
    raise ValueError("只支持对象数组、键值对象或等长列表对象")


def json_to_csv(text: str) -> str:
    rows = _flatten_rows(_load_json(text))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _cell(value) for key, value in row.items()})
    return buffer.getvalue().rstrip("\n")


def jsonl_to_array(text: str) -> str:
    records = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except ValueError as exc:
            raise ValueError(f"第 {number} 行不是合法 JSON：{exc}") from exc
    _require(records, "没有可解析的行")
    return _dump(records)


def _cell(value) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return ""
    return str(value)


def json_keys(text: str) -> str:
    obj = _load_json(text)
    paths: list[str] = []

    def walk(node, prefix: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                path = f"{prefix}.{key}" if prefix else key
                paths.append(path)
                walk(value, path)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{prefix}[{index}]")

    walk(obj, "")
    return "\n".join(paths) if paths else "（没有可提取的键）"


# ---------------------------------------------------------------- Python 字面量


def python_to_json(text: str) -> str:
    try:
        obj = ast.literal_eval(text)
    except (ValueError, SyntaxError) as exc:
        raise ValueError(f"无法解析 Python 字面量：{exc}") from exc
    _require(isinstance(obj, (dict, list, tuple, set)), "只支持字典、列表、元组、集合")
    if isinstance(obj, set):
        obj = sorted(obj, key=str)
    return _dump(obj)


def python_pretty(text: str) -> str:
    try:
        obj = ast.literal_eval(text)
    except (ValueError, SyntaxError) as exc:
        raise ValueError(f"无法解析 Python 字面量：{exc}") from exc
    return pprint.pformat(obj, indent=2, width=88, sort_dicts=False)


# ---------------------------------------------------------------- URL

_TRACKING_PREFIXES = ("utm_", "spm", "from", "share_", "scm", "fbclid", "gclid", "yclid")


def _split_url(text: str):
    parts = urlsplit(text.strip())
    _require(parts.scheme and parts.netloc, "不是合法的完整链接")
    return parts


def url_decode(text: str) -> str:
    return unquote(text.strip())


def url_encode(text: str) -> str:
    return quote(text.strip(), safe=":/?&=#%")


def url_params(text: str) -> str:
    parts = _split_url(text)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if not pairs:
        return f"（没有查询参数）\n\n路径：{parts.path or '/'}"
    rows = [("参数", "值")] + pairs
    widths = [max(display_width(row[0]) for row in rows), max(display_width(row[1]) for row in rows)]
    lines = [f"{_pad('参数', widths[0])}  值", "-" * widths[0] + "  " + "-" * widths[1]]
    for key, value in pairs:
        lines.append(f"{_pad(key, widths[0])}  {value}")
    lines.append("")
    lines.append(f"主机：{parts.netloc}")
    lines.append(f"路径：{parts.path or '/'}")
    return "\n".join(lines)


def url_strip_tracking(text: str) -> str:
    parts = _split_url(text)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(key, value) for key, value in pairs if not key.lower().startswith(_TRACKING_PREFIXES)]
    removed = len(pairs) - len(kept)
    query = urlencode(kept)
    cleaned = urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))
    if removed:
        return f"{cleaned}\n\n（已移除 {removed} 个追踪参数）"
    return cleaned


# ---------------------------------------------------------------- 时间


def _epoch_seconds(text: str) -> int:
    digits = text.strip()
    _require(digits.isdigit(), "时间戳必须是纯数字")
    return int(digits) // 1000 if len(digits) == 13 else int(digits)


def ts_to_local(text: str) -> str:
    seconds = _epoch_seconds(text)
    moment = datetime.fromtimestamp(seconds).astimezone()
    return f"{moment:%Y-%m-%d %H:%M:%S} {moment:%z}"


def ts_to_iso(text: str) -> str:
    seconds = _epoch_seconds(text)
    return datetime.fromtimestamp(seconds, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def ts_toggle_unit(text: str) -> str:
    digits = text.strip()
    _require(digits.isdigit(), "时间戳必须是纯数字")
    return str(int(digits) * 1000) if len(digits) == 10 else str(int(digits) // 1000)


def datetime_to_ts(text: str) -> str:
    raw = text.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"无法解析日期时间：{exc}") from exc
    seconds = int(moment.timestamp())
    return (
        f"秒    {seconds}\n"
        f"毫秒  {seconds * 1000}\n"
        f"本地  {datetime.fromtimestamp(seconds).astimezone():%Y-%m-%d %H:%M:%S %z}"
    )


# ---------------------------------------------------------------- 编码


def _b64_decode(text: str) -> bytes:
    body = re.sub(r"\s+", "", text)
    padded = body + "=" * (-len(body) % 4)
    try:
        return base64.b64decode(padded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError(f"不是合法的 Base64：{exc}") from exc


def b64_decode(text: str) -> str:
    raw = _b64_decode(text)
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("解码成功，但不是可读文本（可能是二进制数据）")


def b64_encode(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def b64_decode_smart(text: str) -> str:
    decoded = b64_decode(text).strip()
    if decoded[:1] in "[{":
        try:
            return _dump(json.loads(decoded))
        except ValueError:
            return decoded
    return decoded


def jwt_decode(text: str) -> str:
    parts = text.strip().split(".")
    _require(len(parts) == 3, "不是合法的 JWT（应为三段）")

    def segment(index: int, title: str) -> str:
        raw = parts[index] + "=" * (-len(parts[index]) % 4)
        try:
            payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
            raise ValueError(f"{title} 解码失败：{exc}") from exc
        return f"----- {title} -----\n{_dump(payload)}"

    header = json.loads(
        base64.urlsafe_b64decode((parts[0] + "=" * (-len(parts[0]) % 4)).encode("ascii")).decode("utf-8")
    )
    payload = json.loads(
        base64.urlsafe_b64decode((parts[1] + "=" * (-len(parts[1]) % 4)).encode("ascii")).decode("utf-8")
    )
    notes = ["----- 说明 -----", "仅解码内容，未校验签名。"]
    claims = {"iat": "签发", "nbf": "生效", "exp": "过期"}
    for key, name in claims.items():
        if isinstance(payload.get(key), (int, float)):
            moment = datetime.fromtimestamp(payload[key]).astimezone()
            state = ""
            if key == "exp":
                state = "（已过期）" if payload[key] < datetime.now().timestamp() else "（未过期）"
            notes.append(f"{name}时间：{moment:%Y-%m-%d %H:%M:%S}{state}")
    return "\n\n".join([segment(0, "Header"), segment(1, "Payload"), "\n".join(notes)])


# ---------------------------------------------------------------- SQL

_SQL_KEYWORDS = {
    "ADD", "ALL", "ALTER", "AND", "ANY", "AS", "ASC", "BEGIN", "BETWEEN", "BY", "CASE",
    "CAST", "CHECK", "COLUMN", "COMMIT", "CONSTRAINT", "CREATE", "CROSS", "DATABASE",
    "DEFAULT", "DELETE", "DESC", "DISTINCT", "DROP", "ELSE", "END", "EXCEPT", "EXISTS",
    "EXPLAIN", "FALSE", "FOR", "FOREIGN", "FROM", "FULL", "GROUP", "HAVING", "IF", "IN",
    "INDEX", "INNER", "INSERT", "INTERSECT", "INTO", "IS", "JOIN", "KEY", "LEFT", "LIKE",
    "LIMIT", "NOT", "NULL", "OFFSET", "ON", "OR", "ORDER", "OUTER", "PRIMARY", "REFERENCES",
    "REPLACE", "RETURNING", "RIGHT", "ROLLBACK", "SELECT", "SET", "TABLE", "THEN", "TRUE",
    "TRUNCATE", "UNION", "UNIQUE", "UPDATE", "USING", "VALUES", "VIEW", "WHEN", "WHERE", "WITH",
}

_SQL_FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX", "COALESCE", "IFNULL", "NULLIF", "CAST", "ROUND",
    "LOWER", "UPPER", "LENGTH", "SUBSTR", "SUBSTRING", "TRIM", "NOW", "ABS", "DATE", "YEAR",
    "MONTH", "DAY", "ROW_NUMBER", "RANK", "DENSE_RANK", "JSON_EXTRACT", "GROUP_CONCAT", "CONCAT",
}

_SQL_TOKEN_RE = re.compile(
    r"('(?:''|[^'])*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/"
    r"|\b\d+(?:\.\d+)?\b|[A-Za-z_][A-Za-z0-9_$]*"
    r"|<=|>=|<>|!=|::|\|\||[(),;.*=<>+\-/])",
    re.S,
)

_SQL_CLAUSE_HEADS = (
    ("GROUP", "BY"), ("ORDER", "BY"), ("LEFT", "OUTER", "JOIN"), ("RIGHT", "OUTER", "JOIN"),
    ("FULL", "OUTER", "JOIN"), ("LEFT", "JOIN"), ("RIGHT", "JOIN"), ("INNER", "JOIN"),
    ("CROSS", "JOIN"), ("UNION", "ALL"),
)


def _upper_token(token: str) -> str:
    if token.startswith(("'", '"', "--", "/*")):
        return token
    upper = token.upper()
    return upper if upper in _SQL_KEYWORDS else token


def _join_tokens(tokens: Sequence[str]) -> str:
    out = ""
    for token in tokens:
        if not out:
            out = token
            continue
        previous = out[-1]
        if token in (",", ")", ";", ".", "::"):
            out += token
        elif previous in ("(", ".", "::"):
            out += token
        elif token == "(":
            word = re.search(r"([A-Za-z_][A-Za-z0-9_$]*)$", out)
            if word and word.group(1).upper() in _SQL_FUNCTIONS:
                out += token
            else:
                out += " " + token
        elif token == "*" and previous in ("(", ",", "."):
            out += token
        else:
            out += " " + token
    return out


def _sql_segments(tokens: Sequence[str]) -> list[tuple[str, list[str]]]:
    """按顶层子句关键字切分，返回 [(子句头, 子句内容 tokens)]。"""
    segments: list[tuple[str, list[str]]] = []
    head: list[str] = []
    body: list[str] = []
    depth = 0

    def flush(next_head: list[str]) -> None:
        nonlocal head, body
        if head or body:
            if not head:
                head = ["SELECT"]
            segments.append((" ".join(head), body))
        head, body = next_head, []

    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "(":
            depth += 1
        elif token == ")":
            depth = max(0, depth - 1)

        matched = None
        if depth == 0 and token.upper() in _SQL_KEYWORDS:
            upper_seq = [item.upper() for item in tokens[index:index + 3]]
            for clause in _SQL_CLAUSE_HEADS:
                if tuple(upper_seq[: len(clause)]) == clause:
                    matched = list(tokens[index:index + len(clause)])
                    break
            if matched is None and token.upper() in {
                "SELECT", "FROM", "WHERE", "HAVING", "LIMIT", "OFFSET", "SET", "VALUES",
                "RETURNING", "UNION", "INSERT", "UPDATE", "DELETE", "WITH", "JOIN",
            }:
                matched = [token]

        if matched:
            flush([item.upper() for item in matched])
            index += len(matched)
            continue
        body.append(_upper_token(token))
        index += 1

    flush([])
    return segments


def _split_top_commas(tokens: Sequence[str]) -> list[list[str]]:
    groups: list[list[str]] = [[]]
    depth = 0
    for token in tokens:
        if token == "(":
            depth += 1
        elif token == ")":
            depth = max(0, depth - 1)
        if token == "," and depth == 0:
            groups.append([])
            continue
        groups[-1].append(token)
    return [group for group in groups if group]


def format_sql(text: str, indent: str = "    ", width: int = 78) -> str:
    tokens = _SQL_TOKEN_RE.findall(text)
    if not tokens:
        return text.strip()

    lines: list[str] = []
    for head, body in _sql_segments(tokens):
        joined = _join_tokens(body)
        one_line = f"{head} {joined}".rstrip()
        if len(one_line) <= width or not body:
            lines.append(one_line)
            continue
        lines.append(head)
        groups = _split_top_commas(body)
        for position, group in enumerate(groups):
            suffix = "," if position < len(groups) - 1 else ""
            lines.append(f"{indent}{_join_tokens(group)}{suffix}")
    return "\n".join(lines)


def minify_sql(text: str) -> str:
    tokens = _SQL_TOKEN_RE.findall(text)
    return _join_tokens([_upper_token(token) for token in tokens])


# ---------------------------------------------------------------- 颜色


def _parse_color(text: str) -> tuple[int, int, int]:
    value = text.strip().lower()
    hex_match = re.fullmatch(r"#([0-9a-f]{3,8})", value)
    if hex_match:
        digits = hex_match.group(1)
        if len(digits) in (3, 4):
            digits = "".join(char * 2 for char in digits[:3])
        elif len(digits) in (6, 8):
            digits = digits[:6]
        return tuple(int(digits[index:index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]

    func_match = re.fullmatch(r"(rgba?|hsla?)\(([^)]+)\)", value)
    if func_match:
        name, raw = func_match.group(1), func_match.group(2)
        numbers = [part for part in re.split(r"[,\s/]+", raw.strip()) if part]
        if name.startswith("rgb") and len(numbers) >= 3:
            channels = []
            for part in numbers[:3]:
                channels.append(round(float(part[:-1]) * 2.55) if part.endswith("%") else int(float(part)))
            return tuple(max(0, min(255, channel)) for channel in channels)  # type: ignore[return-value]
        if name.startswith("hsl") and len(numbers) >= 3:
            hue = float(numbers[0]) / 360.0
            saturation = float(numbers[1].rstrip("%")) / 100.0
            lightness = float(numbers[2].rstrip("%")) / 100.0
            red, green, blue = colorsys.hls_to_rgb(hue, lightness, saturation)
            return round(red * 255), round(green * 255), round(blue * 255)

    raise ValueError("无法识别的颜色格式（支持 HEX / rgb() / hsl()）")


def _to_hsl(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    red, green, blue = (channel / 255 for channel in rgb)
    hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
    return hue * 360, saturation * 100, lightness * 100


def color_convert(text: str) -> str:
    red, green, blue = _parse_color(text)
    hue, saturation, lightness = _to_hsl((red, green, blue))
    return (
        f"HEX   #{red:02X}{green:02X}{blue:02X}\n"
        f"RGB   rgb({red}, {green}, {blue})\n"
        f"HSL   hsl({hue:.0f}, {saturation:.0f}%, {lightness:.0f}%)\n"
        f"亮度  {(0.299 * red + 0.587 * green + 0.114 * blue):.0f} / 255"
        f"（{'浅色底上写字用深色' if (0.299 * red + 0.587 * green + 0.114 * blue) > 140 else '深色底上写字用浅色'}）"
    )


def color_scale(text: str) -> str:
    red, green, blue = _parse_color(text)
    hue, saturation, lightness = _to_hsl((red, green, blue))
    lightness /= 100
    lines = []
    for step in (-30, -15, 0, 15, 30):
        target = max(0.05, min(0.95, lightness + step / 100))
        nr, ng, nb = colorsys.hls_to_rgb(hue / 360, target, saturation / 100)
        lines.append(
            f"#{round(nr * 255):02X}{round(ng * 255):02X}{round(nb * 255):02X}"
            f"  亮度 {target * 100:>5.1f}%  {step:+d}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- 表格


def _table_rows(text: str) -> tuple[list[list[str]], str]:
    sample = text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        delimiter = dialect.delimiter
    except csv.Error:
        for candidate in ("\t", ";", "|", ","):
            if candidate in sample:
                delimiter = candidate
                break
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(cell.strip() for cell in row)]
    _require(len(rows) >= 2, "至少需要两行才能当表格处理")
    width = max(len(row) for row in rows)
    return [row + [""] * (width - len(row)) for row in rows], delimiter


def csv_to_json(text: str) -> str:
    rows, _ = _table_rows(text)
    header = [cell.strip() or f"列{index + 1}" for index, cell in enumerate(rows[0])]
    records = [dict(zip(header, row)) for row in rows[1:]]
    return _dump(records)


def csv_to_markdown(text: str) -> str:
    rows, _ = _table_rows(text)
    widths = [max(display_width(row[index]) for row in rows) for index in range(len(rows[0]))]

    def render(row: Sequence[str]) -> str:
        cells = [_pad(cell, widths[index]) for index, cell in enumerate(row)]
        return "| " + " | ".join(cells) + " |"

    lines = [render(rows[0]), "| " + " | ".join("-" * width for width in widths) + " |"]
    lines.extend(render(row) for row in rows[1:])
    return "\n".join(lines)


def csv_align(text: str) -> str:
    rows, _ = _table_rows(text)
    widths = [max(display_width(row[index]) for row in rows) for index in range(len(rows[0]))]
    return "\n".join("  ".join(_pad(cell, widths[index]) for index, cell in enumerate(row)) for row in rows)


def csv_to_tsv(text: str) -> str:
    rows, _ = _table_rows(text)
    return "\n".join("\t".join(cell.strip() for cell in row) for row in rows)


# ---------------------------------------------------------------- 通用文本


def _lines(text: str) -> list[str]:
    return text.splitlines()


def dedup_lines(text: str) -> str:
    seen: set[str] = set()
    kept = []
    for line in _lines(text):
        key = line.strip()
        if key in seen:
            continue
        seen.add(key)
        kept.append(line)
    return "\n".join(kept)


def sort_lines(text: str) -> str:
    return "\n".join(sorted(_lines(text)))


def trim_lines(text: str) -> str:
    return "\n".join(line.rstrip() for line in _lines(text)).strip()


def remove_blank_lines(text: str) -> str:
    return "\n".join(line for line in _lines(text) if line.strip())


def number_lines(text: str) -> str:
    lines = _lines(text)
    width = len(str(len(lines)))
    return "\n".join(f"{index:>{width}}  {line}" for index, line in enumerate(lines, start=1))


def to_upper(text: str) -> str:
    return text.upper()


def to_lower(text: str) -> str:
    return text.lower()


def text_stats(text: str) -> str:
    lines = _lines(text)
    han = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    words = len(re.findall(r"[A-Za-z][A-Za-z'-]*", text))
    longest = max((len(line) for line in lines), default=0)
    packed = len(re.sub(r"\s", "", text))
    rows = [
        ("字符数（含空白）", len(text)),
        ("字符数（不含空白）", packed),
        ("汉字", han),
        ("英文单词", words),
        ("行数", len(lines)),
        ("非空行", sum(1 for line in lines if line.strip())),
        ("最长行", f"{longest} 字符"),
    ]
    width = max(display_width(label) for label, _value in rows)
    return "\n".join(f"{_pad(label, width)}  {value}" for label, value in rows)


def _extract(pattern: str, text: str, empty: str) -> str:
    found = []
    for item in re.findall(pattern, text):
        value = item if isinstance(item, str) else item[0]
        if value not in found:
            found.append(value)
    return "\n".join(found) if found else empty


def extract_urls(text: str) -> str:
    return _extract(r"https?://[^\s\"'<>)]+", text, "（没有找到链接）")


def extract_emails(text: str) -> str:
    return _extract(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text, "（没有找到邮箱）")


def extract_numbers(text: str) -> str:
    return _extract(r"-?\d+(?:\.\d+)?", text, "（没有找到数字）")


def numbers_stats(text: str) -> str:
    raw = [token for token in re.split(r"[\s,;]+", text.strip()) if token]
    values = []
    for token in raw:
        try:
            values.append(float(token))
        except ValueError as exc:
            raise ValueError(f"遇到非数字内容：{token}") from exc
    _require(values, "没有可统计的数字")
    ordered = sorted(values)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    total = sum(values)
    return (
        f"个数  {len(values)}\n"
        f"合计  {total:g}\n"
        f"均值  {total / len(values):g}\n"
        f"最小  {min(values):g}\n"
        f"最大  {max(values):g}\n"
        f"中位  {median:g}\n"
        f"极差  {max(values) - min(values):g}"
    )


def reverse_text(text: str) -> str:
    return text[::-1]


def quote_string(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


# ---------------------------------------------------------------- 注册表

ACTIONS: list[Action] = [
    # JSON
    Action("json.pretty", "美化 JSON", "JSON", json_pretty, ("json",), "4 空格缩进，中文不转义"),
    Action("json.minify", "压缩成一行", "JSON", json_minify, ("json",), "适合塞进配置或 URL"),
    Action("json.sort", "键名排序", "JSON", json_sort_keys, ("json",), "递归排序，方便对比两份数据"),
    Action("json.topython", "转 Python 字面量", "JSON", json_to_python, ("json",), "True / None / 单引号"),
    Action("json.tocsv", "转 CSV 表格", "JSON", json_to_csv, ("json", "jsonl"), "对象数组或键值对象"),
    Action("json.keys", "提取所有键路径", "JSON", json_keys, ("json",), "列出 a.b[0].c 形式的路径"),
    Action("jsonl.array", "合并成 JSON 数组", "JSON", jsonl_to_array, ("jsonl",), "逐行日志转标准数组"),
    # Python
    Action("py.tojson", "转成 JSON", "Python", python_to_json, ("python_literal",), "单引号字典也能转"),
    Action("py.pretty", "美化（pprint）", "Python", python_pretty, ("python_literal",), "按 Python 习惯排版"),
    # URL
    Action("url.decode", "URL 解码", "URL", url_decode, ("url", "url_list"), "%E4%BD%A0 → 你"),
    Action("url.encode", "URL 编码", "URL", url_encode, ("url",), "保留 :/?#&= 结构"),
    Action("url.params", "拆解查询参数", "URL", url_params, ("url",), "参数逐条对齐"),
    Action("url.strip", "去掉追踪参数", "URL", url_strip_tracking, ("url",), "清理 utm_* / fbclid 等"),
    # 时间
    Action("ts.local", "时间戳转本地时间", "时间", ts_to_local, ("timestamp",), "带时区偏移"),
    Action("ts.iso", "时间戳转 ISO 8601", "时间", ts_to_iso, ("timestamp",), "适合写日志和接口"),
    Action("ts.toggle", "秒 / 毫秒互换", "时间", ts_toggle_unit, ("timestamp",), "10 位 ↔ 13 位"),
    Action("dt.tots", "日期时间转时间戳", "时间", datetime_to_ts, ("datetime",), "同时给出秒和毫秒"),
    # 编码
    Action("b64.decode", "Base64 解码", "编码", b64_decode, ("base64",), "自动识别 UTF-8 / GBK"),
    Action("b64.encode", "Base64 编码", "编码", b64_encode, ("text", "url", "json"), "UTF-8 输入"),
    Action("b64.smart", "解码并美化", "编码", b64_decode_smart, ("base64",), "解出来是 JSON 就顺手格式化"),
    Action("jwt.decode", "解析 JWT", "编码", jwt_decode, ("jwt",), "看 Header / Payload 和过期时间"),
    # SQL
    Action("sql.format", "格式化 SQL", "SQL", format_sql, ("sql",), "关键字大写、按子句换行"),
    Action("sql.minify", "压成一行", "SQL", minify_sql, ("sql",), "日志里贴 SQL 用"),
    # 颜色
    Action("color.convert", "转换颜色格式", "颜色", color_convert, ("color",), "HEX / RGB / HSL 互转"),
    Action("color.scale", "生成色阶", "颜色", color_scale, ("color",), "同色相五档明暗"),
    # 表格
    Action("table.tojson", "转 JSON", "表格", csv_to_json, ("csv", "markdown_table"), "首行当表头"),
    Action("table.tomd", "转 Markdown 表格", "表格", csv_to_markdown, ("csv", "markdown_table"), "按显示宽度对齐"),
    Action("table.align", "对齐列宽", "表格", csv_align, ("csv", "markdown_table"), "空格补齐，肉眼看齐"),
    Action("table.totsv", "转 Tab 分隔", "表格", csv_to_tsv, ("csv", "markdown_table"), "直接粘进 Excel"),
    # 数字
    Action("nums.stats", "求和与统计", "数字", numbers_stats, ("numbers",), "合计 / 均值 / 极值 / 中位"),
    # 通用
    Action("text.dedup", "去掉重复行", "通用", dedup_lines, (), "保留首次出现"),
    Action("text.sort", "按行排序", "通用", sort_lines, (), "字典序升序"),
    Action("text.trim", "清理行尾空白", "通用", trim_lines, (), "顺手去掉首尾空行"),
    Action("text.noblank", "删除空行", "通用", remove_blank_lines, (), "压缩成紧凑文本"),
    Action("text.number", "加上行号", "通用", number_lines, (), "引用代码片段时好用"),
    Action("text.upper", "转大写", "通用", to_upper, (), "英文与数字生效"),
    Action("text.lower", "转小写", "通用", to_lower, (), "英文与数字生效"),
    Action("text.stats", "统计字数", "通用", text_stats, (), "字符 / 汉字 / 词 / 行"),
    Action("text.urls", "提取链接", "通用", extract_urls, (), "去重后逐行列出"),
    Action("text.emails", "提取邮箱", "通用", extract_emails, (), "去重后逐行列出"),
    Action("text.numbers", "提取数字", "通用", extract_numbers, (), "去重后逐行列出"),
    Action("text.quote", "转义为字符串", "通用", quote_string, (), "可直接贴进代码"),
    Action("text.reverse", "反转文本", "通用", reverse_text, (), "验字序、玩一下"),
]

ACTIONS_BY_ID = {action.id: action for action in ACTIONS}
GROUP_ORDER = ["JSON", "Python", "URL", "时间", "编码", "SQL", "颜色", "表格", "数字", "通用"]

# 每类内容默认推荐的动作，界面会把它高亮成"建议"
PREFERRED = {
    "json": "json.pretty",
    "json_broken": "json.pretty",
    "jsonl": "jsonl.array",
    "python_literal": "py.tojson",
    "url": "url.params",
    "url_list": "url.decode",
    "timestamp": "ts.local",
    "datetime": "dt.tots",
    "base64": "b64.smart",
    "jwt": "jwt.decode",
    "sql": "sql.format",
    "color": "color.convert",
    "csv": "table.tomd",
    "markdown_table": "table.align",
    "numbers": "nums.stats",
    "text": "text.stats",
}


# 识别类型 -> 动作注册表里的类型别名（"看起来是 JSON 但坏了" 也能用 JSON 动作）
KIND_ALIASES = {"json_broken": "json"}


def actions_for(kind: str) -> list[Action]:
    """返回适用于该类型的动作：专属动作在前，通用动作在后。"""
    target = KIND_ALIASES.get(kind, kind)
    specific = [action for action in ACTIONS if action.kinds and target in action.kinds]
    universal = [action for action in ACTIONS if not action.kinds]
    return specific + universal


def recommend(kind: str) -> Action | None:
    action_id = PREFERRED.get(kind)
    if action_id and action_id in ACTIONS_BY_ID:
        return ACTIONS_BY_ID[action_id]
    applicable = actions_for(kind)
    return applicable[0] if applicable else None


def apply_action(action_id: str, text: str) -> str:
    action = ACTIONS_BY_ID.get(action_id)
    if action is None:
        raise ValueError(f"未知动作：{action_id}")
    if not text.strip():
        raise ValueError("输入为空")
    return action.func(text)


def grouped_actions(kind: str) -> list[tuple[str, list[Action]]]:
    """按分组返回可用动作，空分组会被剔除。"""
    applicable = actions_for(kind)
    result = []
    for group in GROUP_ORDER:
        items = [action for action in applicable if action.group == group]
        if items:
            result.append((group, items))
    return result
