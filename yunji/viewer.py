"""文本查看器：带行号、语法高亮、查找、跳转、缩放的只读视图。"""

from __future__ import annotations

import os
from pathlib import Path

from PyQt5.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QTextCursor,
    QTextDocument,
)
from PyQt5.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .file_io import convert_size, read_text_file_with_fallback
from .filetypes import language_for_path
from .highlighters import make_highlighter

MAX_PREVIEW_BYTES = 10 * 1024 * 1024


def editor_font(size: int = 11) -> QFont:
    available = set(QFontDatabase().families())
    for family in (
        "JetBrains Mono",
        "Cascadia Mono",
        "Cascadia Code",
        "Sarasa Mono SC",
        "Consolas",
        "Microsoft YaHei Mono",
    ):
        if family in available:
            font = QFont(family, size)
            font.setStyleHint(QFont.Monospace)
            return font
    return QFont("Consolas", size)


class LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEdit"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event):  # noqa: N802
        self.editor.paint_line_numbers(event)


class CodeEdit(QPlainTextEdit):
    """带行号与缩放能力的编辑框，查看器里以只读方式使用。"""

    focus_changed = pyqtSignal(bool)
    zoom_changed = pyqtSignal(int)

    def __init__(self, read_only: bool = False, numbers: bool = False, parent=None):
        super().__init__(parent)
        self.setReadOnly(read_only)
        self.setFrameShape(QFrame.NoFrame)
        self._base_point = 11
        self.setFont(editor_font(self._base_point))
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self._numbers_visible = numbers
        self._gutter_bg = QColor("#0f141a")
        self._gutter_fg = QColor("#46586a")
        self._highlighter = None
        self._language = None
        self._colors = {}

        self.line_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_width)
        self.updateRequest.connect(self._update_area)
        self._update_width()

    # -------------------------------------------------------- 外观

    def set_colors(self, colors: dict) -> None:
        self._colors = dict(colors)
        self._gutter_bg = QColor(colors.get("gutter_bg", "#0f141a"))
        self._gutter_fg = QColor(colors.get("gutter", "#46586a"))
        if self._language:
            self.set_language(self._language)
        self.line_area.update()

    def set_language(self, language: str | None) -> None:
        self._language = language
        document = self.document()
        if self._highlighter is not None:
            self._highlighter.setDocument(None)
            self._highlighter = None
        if not language or not self._colors:
            return
        self._highlighter = make_highlighter(language, document, self._colors)
        if self._highlighter is not None:
            self._highlighter.rehighlight()

    def set_line_numbers_visible(self, visible: bool) -> None:
        self._numbers_visible = bool(visible)
        self._update_width()

    # -------------------------------------------------------- 行号

    def line_number_width(self) -> int:
        if not self._numbers_visible:
            return 0
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_width(self, _value: int = 0) -> None:
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)
        self.line_area.setVisible(self._numbers_visible)

    def _update_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_area.scroll(0, dy)
        else:
            self.line_area.update(0, rect.y(), self.line_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_width()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        box = self.contentsRect()
        self.line_area.setGeometry(
            QRect(box.left(), box.top(), self.line_number_width(), box.height())
        )

    def paint_line_numbers(self, event) -> None:
        if not self._numbers_visible:
            return
        painter = QPainter(self.line_area)
        painter.fillRect(event.rect(), self._gutter_bg)
        painter.setFont(self.font())
        painter.setPen(self._gutter_fg)

        block = self.firstVisibleBlock()
        number = block.blockNumber()
        offset = self.contentOffset()
        top = int(self.blockBoundingGeometry(block).translated(offset).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        height = self.fontMetrics().height()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    0, top, self.line_area.width() - 8, height, Qt.AlignRight, str(number + 1)
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            number += 1

    # -------------------------------------------------------- 缩放

    def wheelEvent(self, event):  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            self.zoom(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    def zoom(self, delta: int) -> None:
        size = max(6, min(48, self.font().pointSize() + delta))
        font = self.font()
        font.setPointSize(size)
        self.setFont(font)
        self._update_width()
        self.zoom_changed.emit(round(size / self._base_point * 100))

    def focusInEvent(self, event):  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        self.focus_changed.emit(False)


class FindBar(QWidget):
    """贴在编辑器底部的查找条。"""

    closed = pyqtSignal()

    def __init__(self, editor: CodeEdit, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.setObjectName("FindBar")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(6)

        self.input = QLineEdit()
        self.input.setPlaceholderText("查找内容（回车下一个，Shift+回车上一个）")
        self.input.textChanged.connect(self.refresh_count)
        self.input.returnPressed.connect(self.find_next)

        self.count = QLabel("0/0")
        self.count.setObjectName("Hint")
        self.count.setMinimumWidth(52)
        self.count.setAlignment(Qt.AlignCenter)

        previous_button = self._button("上一个", lambda: self.find_next(True))
        next_button = self._button("下一个", lambda: self.find_next(False))
        close_button = self._button("关闭", self.close_bar)

        layout.addWidget(self.input, 1)
        layout.addWidget(self.count)
        layout.addWidget(previous_button)
        layout.addWidget(next_button)
        layout.addWidget(close_button)

    def _button(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Small")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def open_bar(self) -> None:
        selected = self.editor.textCursor().selectedText()
        if selected and "\n" not in selected:
            self.input.setText(selected)
        self.input.setFocus()
        self.input.selectAll()
        self.refresh_count()

    def close_bar(self) -> None:
        self.hide()
        self.closed.emit()
        self.editor.setFocus()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close_bar()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ShiftModifier:
            self.find_next(True)
            return
        super().keyPressEvent(event)

    def find_next(self, backward: bool = False) -> None:
        text = self.input.text()
        if not text:
            return
        document = self.editor.document()
        flags = QTextDocument.FindFlags()
        if backward:
            flags |= QTextDocument.FindBackward
        cursor = self.editor.textCursor()
        found = document.find(text, cursor, flags)
        if found.isNull():
            edge = QTextCursor(document)
            edge.movePosition(QTextCursor.End if backward else QTextCursor.Start)
            found = document.find(text, edge, flags)
        if found.isNull():
            self.count.setText("0/0")
            return
        self.editor.setTextCursor(found)
        self.editor.centerCursor()
        self.refresh_count()

    def refresh_count(self) -> None:
        text = self.input.text()
        if not text:
            self.count.setText("0/0")
            return
        document = self.editor.document()
        cursor = QTextCursor(document)
        total = 0
        current = 0
        selection = self.editor.textCursor()
        selection_start, selection_end = selection.selectionStart(), selection.selectionEnd()
        while total < 5000:
            cursor = document.find(text, cursor, QTextDocument.FindFlags())
            if cursor.isNull():
                break
            total += 1
            if (
                not current
                and cursor.selectionStart() == selection_start
                and cursor.selectionEnd() == selection_end
            ):
                current = total
        self.count.setText(f"{current}/{total}" if total else "0/0")


class FileViewer(QFrame):
    """只读文件查看器。"""

    status = pyqtSignal(str)
    file_loaded = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.path: str | None = None
        self.encoding: str = "utf-8"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self.name_label = QLabel("未打开文件")
        self.name_label.setObjectName("FileName")
        self.name_label.setMaximumWidth(420)
        self.meta_label = QLabel("拖入文件，或按 Ctrl+O 打开")
        self.meta_label.setObjectName("Hint")
        self.meta_label.setMaximumWidth(360)
        self.header.addWidget(self.name_label)
        self.header.addWidget(self.meta_label)
        self.header.addStretch(1)

        layout.addLayout(self.header)

        self.editor = CodeEdit(read_only=True, numbers=True)
        self.editor.setPlaceholderText(
            "把文件拖进来，或按 Ctrl+O 打开。\n右侧「加工台」可以处理剪贴板里的文本。"
        )
        layout.addWidget(self.editor, 1)

        self.find_bar = FindBar(self.editor)
        self.find_bar.hide()
        self.find_bar.closed.connect(self.editor.setFocus)
        layout.addWidget(self.find_bar)

        self.editor.zoom_changed.connect(lambda percent: self.status.emit(f"缩放 {percent}%"))

    def notice(self, text: str) -> None:
        """在没打开文件时，把失败原因直接写到空白区，避免出现“一片白”。"""
        if self.path:
            return
        self.meta_label.setText(text)
        self.editor.setPlaceholderText(text)

    # -------------------------------------------------------- 按钮

    def add_header_widget(self, widget: QWidget) -> None:
        self.header.addWidget(widget)

    def make_button(self, text: str, slot, tip: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Small")
        button.setCursor(Qt.PointingHandCursor)
        if tip:
            button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    # -------------------------------------------------------- 加载

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开文件", "", "所有文件 (*)")
        if path:
            self.load(path)

    def load(self, path) -> bool:
        target = os.path.abspath(os.fspath(path))
        try:
            size = os.path.getsize(target)
        except OSError as exc:
            self.status.emit(f"打不开 {Path(target).name}：{exc}")
            return False

        try:
            with open(target, "rb") as handle:
                head = handle.read(2048)
        except OSError as exc:
            self.status.emit(f"读取失败：{exc}")
            return False

        if b"\x00" in head:
            self.status.emit(f"{Path(target).name} 看起来是二进制文件，无法按文本查看")
            return False

        truncated = size > MAX_PREVIEW_BYTES
        try:
            if truncated:
                with open(target, "rb") as handle:
                    raw = handle.read(MAX_PREVIEW_BYTES)
                text = raw.decode("utf-8", errors="replace")
                encoding = "utf-8"
            else:
                text, encoding = read_text_file_with_fallback(target)
        except OSError as exc:
            self.status.emit(f"读取失败：{exc}")
            return False

        self.path = target
        self.encoding = encoding
        self.editor.blockSignals(True)
        try:
            self.editor.setPlainText(text)
        finally:
            self.editor.blockSignals(False)
        self.editor.set_language(language_for_path(target))
        self.editor.moveCursor(QTextCursor.Start)
        self.editor.verticalScrollBar().setValue(0)

        self.name_label.setText(Path(target).name)
        self.name_label.setToolTip(target)
        note = "（只显示前 10 MB）" if truncated else ""
        self.meta_label.setText(
            f"{encoding} · {convert_size(size)}{note} · {self.editor.blockCount()} 行"
        )
        self.find_bar.hide()
        self.status.emit(f"已打开 {Path(target).name}")
        self.file_loaded.emit(target)
        return True

    def reload(self) -> None:
        if self.path:
            self.load(self.path)
        else:
            self.status.emit("还没有打开文件")

    # -------------------------------------------------------- 操作

    def toggle_wrap(self, enabled: bool) -> None:
        self.editor.setLineWrapMode(
            QPlainTextEdit.WidgetWidth if enabled else QPlainTextEdit.NoWrap
        )
        self.status.emit("自动换行：开" if enabled else "自动换行：关")

    def show_find(self) -> None:
        self.find_bar.show()
        self.find_bar.open_bar()

    def goto_line(self) -> None:
        total = self.editor.blockCount()
        line, ok = QInputDialog.getInt(self, "跳到行", f"行号（1 - {total}）", 1, 1, total, 1)
        if not ok:
            return
        block = self.editor.document().findBlockByNumber(line - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.setFocus()

    def selection(self) -> str:
        return self.editor.textCursor().selectedText().replace("\u2029", "\n")
