"""界面主题：深色 / 浅色两套配色与样式表。"""

from __future__ import annotations

from string import Template

PALETTES = {
    "dark": {
        "bg": "#0e1116",
        "panel": "#131920",
        "panel2": "#0f141a",
        "hover": "#1b232c",
        "border": "#202a34",
        "border_soft": "#1a222b",
        "text": "#dbe6f0",
        "dim": "#7d8fa1",
        "faint": "#56697c",
        "accent": "#2dd4bf",
        "accent_soft": "rgba(45, 212, 191, 0.12)",
        "accent_line": "rgba(45, 212, 191, 0.35)",
        "accent_text": "#04231f",
        "danger": "#ff7a85",
    },
    "light": {
        "bg": "#f5f7fa",
        "panel": "#ffffff",
        "panel2": "#fbfcfd",
        "hover": "#eaeff5",
        "border": "#dce4ee",
        "border_soft": "#e8eef5",
        "text": "#1b2733",
        "dim": "#63758a",
        "faint": "#8b9bad",
        "accent": "#0e9384",
        "accent_soft": "rgba(14, 147, 132, 0.10)",
        "accent_line": "rgba(14, 147, 132, 0.35)",
        "accent_text": "#ffffff",
        "danger": "#c0392b",
    },
}

TOKENS = {
    "dark": {
        "key": "#7fd3ff",
        "string": "#9ee493",
        "number": "#ffb86b",
        "keyword": "#c792ea",
        "literal": "#ffd479",
        "comment": "#5f7183",
        "punct": "#64798c",
        "error": "#ff7a85",
        "warn": "#ffcb6b",
        "gutter": "#46586a",
        "gutter_bg": "#0f141a",
    },
    "light": {
        "key": "#0550ae",
        "string": "#0a7d32",
        "number": "#b45309",
        "keyword": "#7c3aed",
        "literal": "#b45309",
        "comment": "#8b98a5",
        "punct": "#57606a",
        "error": "#b3261e",
        "warn": "#a15c00",
        "gutter": "#9aa8b8",
        "gutter_bg": "#f1f4f8",
    },
}

_QSS = Template(
    """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    outline: none;
}
QMainWindow, QWidget#Root {
    background: $bg;
}
QFrame#Header {
    background: $panel;
    border-bottom: 1px solid $border;
}
QFrame#Footer {
    background: $panel;
    border-top: 1px solid $border;
}
QFrame#Strip {
    background: $panel;
    border-left: 1px solid $border;
}
QPushButton#StripButton {
    background: transparent;
    border: none;
    color: $dim;
    font-size: 11px;
    padding: 8px 1px;
}
QPushButton#StripButton:hover {
    color: $accent;
    background: $hover;
}
QFrame#Drawer {
    background: $panel;
    border-left: 1px solid $border;
}
QScrollArea#ActionPane {
    background: $panel2;
    border: 1px solid $border_soft;
    border-radius: 6px;
}
QLabel#FileName {
    color: $text;
    font-size: 13px;
    font-weight: 600;
}
QLineEdit {
    background: $panel2;
    color: $text;
    border: 1px solid $border;
    border-radius: 5px;
    padding: 4px 8px;
    selection-background-color: $accent_soft;
}
QLineEdit:focus {
    border: 1px solid $accent_line;
}
QPushButton#Small {
    font-size: 11px;
    padding: 3px 8px;
}
QSplitter::handle:vertical {
    background: $border_soft;
    height: 1px;
}
QLabel#Title {
    color: $text;
    font-size: 15px;
    font-weight: 600;
}
QLabel#Subtitle {
    color: $faint;
    font-size: 11px;
}
QLabel#Badge {
    color: $accent;
    background: $accent_soft;
    border: 1px solid $accent_line;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
}
QLabel#PanelTitle {
    color: $dim;
    font-size: 11px;
    letter-spacing: 1px;
}
QLabel#Hint {
    color: $faint;
    font-size: 11px;
}
QFrame#Panel {
    background: $panel;
    border: 1px solid $border;
    border-radius: 8px;
}
QFrame#Panel[focused="true"] {
    border: 1px solid $accent_line;
}
QPlainTextEdit {
    background: transparent;
    border: none;
    color: $text;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QPushButton {
    color: $dim;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
}
QPushButton:hover {
    background: $hover;
    color: $text;
}
QPushButton:pressed {
    background: $border;
}
QPushButton:disabled {
    color: $faint;
}
QPushButton#Action {
    text-align: left;
    padding: 7px 10px;
    color: $text;
}
QPushButton#Action:hover {
    background: $hover;
    border: 1px solid $border;
}
QPushButton#Action[recommended="true"] {
    background: $accent_soft;
    border: 1px solid $accent_line;
    color: $accent;
    font-weight: 600;
}
QPushButton#SectionHeader {
    text-align: left;
    color: $faint;
    font-size: 11px;
    padding: 6px 4px 2px 4px;
}
QPushButton#SectionHeader:hover {
    color: $dim;
    background: transparent;
}
QPushButton#Primary {
    background: $accent;
    color: $accent_text;
    font-weight: 600;
    border: none;
    padding: 7px 18px;
}
QPushButton#Primary:hover {
    background: $accent;
    color: $accent_text;
}
QPushButton#Primary:disabled {
    background: $border;
    color: $faint;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    width: 9px;
    background: transparent;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: $border;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: $faint;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    height: 9px;
    background: transparent;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: $border;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QSplitter::handle {
    background: transparent;
    width: 8px;
}
QStatusBar {
    background: $panel;
    border-top: 1px solid $border;
    color: $dim;
}
QMenu {
    background: $panel;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 4px;
    color: $text;
}
QMenu::item {
    padding: 6px 22px 6px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background: $hover;
}
QToolTip {
    background: $panel;
    color: $text;
    border: 1px solid $border;
    padding: 5px 8px;
}
QCheckBox, QLabel {
    color: $text;
}
QComboBox {
    background: $panel2;
    color: $text;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 4px 8px;
}
QListWidget {
    background: $panel2;
    color: $text;
    border: 1px solid $border;
    border-radius: 6px;
}
QListWidget::item {
    padding: 8px 10px;
    border-radius: 4px;
}
QListWidget::item:selected {
    background: $accent_soft;
    color: $accent;
}
QDialog {
    background: $bg;
}
"""
)


def stylesheet(theme: str) -> str:
    palette = PALETTES.get(theme, PALETTES["dark"])
    return _QSS.substitute(palette)


def tokens(theme: str) -> dict:
    return TOKENS.get(theme, TOKENS["dark"])


def is_dark(theme: str) -> bool:
    return (theme or "dark") != "light"
