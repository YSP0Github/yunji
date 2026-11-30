"""输出区/输入区的轻量语法高亮（JSON、Python、SQL、Markdown）。"""

from __future__ import annotations

import re

from PyQt5.QtCore import QRegularExpression
from PyQt5.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

PYTHON_KEYWORDS = {
    "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class",
    "continue", "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
    "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return",
    "try", "while", "with", "yield", "match", "case",
}

SQL_KEYWORDS = {
    "SELECT", "FROM", "WHERE", "GROUP", "ORDER", "BY", "HAVING", "LIMIT", "OFFSET", "JOIN",
    "LEFT", "RIGHT", "INNER", "OUTER", "FULL", "CROSS", "ON", "AS", "AND", "OR", "NOT",
    "INSERT", "INTO", "VALUES", "UPDATE", "SET", "DELETE", "CREATE", "TABLE", "ALTER", "DROP",
    "INDEX", "VIEW", "DISTINCT", "UNION", "ALL", "EXCEPT", "INTERSECT", "CASE", "WHEN", "THEN",
    "ELSE", "END", "NULL", "IS", "IN", "LIKE", "BETWEEN", "EXISTS", "DESC", "ASC", "WITH",
    "RETURNING", "PRIMARY", "KEY", "FOREIGN", "REFERENCES", "DEFAULT", "COUNT", "SUM", "AVG",
}


def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    text_format = QTextCharFormat()
    text_format.setForeground(QColor(color))
    if bold:
        text_format.setFontWeight(QFont.Bold)
    if italic:
        text_format.setFontItalic(True)
    return text_format


class RuleHighlighter(QSyntaxHighlighter):
    """按 (正则, 格式, 捕获组) 规则逐块着色。"""

    def __init__(self, document, rules):
        super().__init__(document)
        self.rules = rules

    def highlightBlock(self, text: str) -> None:
        for pattern, text_format, group in self.rules:
            match = pattern.globalMatch(text)
            while match.hasNext():
                captured = match.next()
                start = captured.capturedStart(group)
                length = captured.capturedLength(group)
                if start >= 0 and length > 0:
                    self.setFormat(start, length, text_format)


def _rules_for(language: str, colors: dict):
    string = _fmt(colors["string"])
    number = _fmt(colors["number"])
    key = _fmt(colors["key"])
    keyword = _fmt(colors["keyword"], bold=True)
    literal = _fmt(colors["literal"])
    comment = _fmt(colors["comment"], italic=True)
    punct = _fmt(colors["punct"])

    if language == "json":
        return [
            (QRegularExpression(r'"(?:\\.|[^"\\])*"'), string, 0),
            (QRegularExpression(r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), number, 0),
            (QRegularExpression(r"\b(?:true|false|null)\b"), literal, 0),
            (QRegularExpression(r"[{}\[\],:]"), punct, 0),
            (QRegularExpression(r'"(?:\\.|[^"\\])*"(?=\s*:)'), key, 0),
        ]

    if language == "python":
        rules = [
            (QRegularExpression(r"(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"), string, 0),
            (QRegularExpression(r"\b\d+(?:\.\d+)?\b"), number, 0),
            (QRegularExpression(r"#[^\n]*"), comment, 0),
            (QRegularExpression(r"\b(?:True|False|None)\b"), literal, 0),
        ]
        for word in sorted(PYTHON_KEYWORDS):
            rules.append((QRegularExpression(rf"\b{word}\b"), keyword, 0))
        return rules

    if language == "sql":
        rules = [
            (QRegularExpression(r"'(?:''|[^'])*'"), string, 0),
            (QRegularExpression(r"--[^\n]*"), comment, 0),
            (QRegularExpression(r"\b\d+(?:\.\d+)?\b"), number, 0),
        ]
        for word in sorted(SQL_KEYWORDS):
            rules.append(
                (QRegularExpression(rf"\b{word}\b", QRegularExpression.CaseInsensitiveOption), keyword, 0)
            )
        return rules

    if language == "markdown":
        return [
            (QRegularExpression(r"^#{1,6}\s.*$"), _fmt(colors["key"], bold=True), 0),
            (QRegularExpression(r"\*\*[^*]+\*\*"), _fmt(colors["literal"], bold=True), 0),
            (QRegularExpression(r"`[^`]+`"), string, 0),
            (QRegularExpression(r"\[[^\]]*\]\([^)]*\)"), _fmt(colors["keyword"]), 0),
            (QRegularExpression(r"^\s*[-*+]\s"), punct, 0),
            (QRegularExpression(r"^\s*>\s.*$"), comment, 0),
        ]

    if language == "yaml":
        return [
            (QRegularExpression(r"#[^\n]*"), comment, 0),
            (QRegularExpression(r"'[^']*'|\"[^\"]*\""), string, 0),
            (QRegularExpression(r"\b-?\d+(?:\.\d+)?\b"), number, 0),
            (
                QRegularExpression(
                    r"\b(?:true|false|null|yes|no|on|off)\b", QRegularExpression.CaseInsensitiveOption
                ),
                literal,
                0,
            ),
            (QRegularExpression(r"^[ \t-]*[\w./\-]+(?=\s*:)"), key, 0),
        ]

    if language == "ini":
        return [
            (QRegularExpression(r"^\s*[;#].*$"), comment, 0),
            (QRegularExpression(r"^\s*\[[^\]]*\]"), keyword, 0),
            (QRegularExpression(r"^\s*[\w.\-]+(?=\s*[=:])"), key, 0),
            (QRegularExpression(r"'[^']*'|\"[^\"]*\""), string, 0),
            (QRegularExpression(r"\b-?\d+(?:\.\d+)?\b"), number, 0),
        ]

    if language == "log":
        return [
            (
                QRegularExpression(r"\b(?:ERROR|FATAL|CRITICAL|Traceback)\b"),
                _fmt(colors.get("error", "#ff7a85"), bold=True),
                0,
            ),
            (QRegularExpression(r"\b(?:WARN|WARNING)\b"), _fmt(colors.get("warn", "#ffcb6b"), bold=True), 0),
            (QRegularExpression(r"\bINFO\b"), _fmt(colors["key"], bold=True), 0),
            (QRegularExpression(r"\b(?:DEBUG|TRACE)\b"), comment, 0),
            (QRegularExpression(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"), comment, 0),
        ]

    return []


def language_for_kind(kind: str) -> str | None:
    mapping = {
        "json": "json",
        "json_broken": "json",
        "jsonl": "json",
        "python_literal": "python",
        "sql": "sql",
        "markdown_table": "markdown",
    }
    return mapping.get(kind)


def make_highlighter(language: str | None, document, colors: dict):
    """创建高亮器；语言未知时返回 None。调用方必须保存返回值，否则会被回收。"""
    if not language:
        return None
    rules = _rules_for(language, colors)
    if not rules:
        return None
    return RuleHighlighter(document, rules)


def highlight_for_text(language: str | None, text: str, colors: dict):
    """输出区高亮：根据动作结果再判断一次，避免格式对不上。"""
    if not language:
        return None
    stripped = (text or "").lstrip()
    if language == "json" and not stripped[:1] in "[{":
        return None
    if language == "sql" and not re.match(r"\s*(?:SELECT|WITH|INSERT|UPDATE|DELETE|CREATE)", stripped, re.I):
        return None
    return language


def looks_like_markdown_table(text: str) -> bool:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return len(lines) >= 2 and lines[0].count("|") >= 2 and bool(re.fullmatch(r"[\s|:\-]+", lines[1]))
