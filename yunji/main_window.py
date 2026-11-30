"""主窗口：左边输入、中间动作、右边输出。"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from PyQt5.QtCore import QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QFontDatabase, QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import theme, transforms
from .detectors import detect
from .file_io import read_text_file_with_fallback
from .highlighters import language_for_kind, make_highlighter
from .settings import History, Settings

APP_TITLE = "云记 · 文本加工台"


def _editor_font(size: int = 11) -> QFont:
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


class CodeEdit(QPlainTextEdit):
    """带语法高亮切换能力的编辑框。"""

    focus_changed = pyqtSignal(bool)

    def __init__(self, read_only: bool = False, parent=None):
        super().__init__(parent)
        self.setReadOnly(read_only)
        self.setFont(_editor_font())
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._highlighter = None
        self._language = None
        self._colors = {}
        metrics = self.fontMetrics()
        self.setTabStopDistance(metrics.horizontalAdvance(" ") * 4)
        self.setPlaceholderText("")

    def set_colors(self, colors: dict) -> None:
        self._colors = dict(colors)
        if self._language:
            self.set_language(self._language)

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

    def focusInEvent(self, event):  # noqa: N802 - Qt 命名
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event):  # noqa: N802 - Qt 命名
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def keyPressEvent(self, event):  # noqa: N802
        # 输入框里 Tab 直接缩进，不要跳焦点
        if event.key() == Qt.Key_Tab and not self.isReadOnly():
            self.insertPlainText("    ")
            return
        super().keyPressEvent(event)


class Panel(QFrame):
    def __init__(self, title: str, editor: CodeEdit, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 11)
        layout.setSpacing(4)

        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PanelTitle")
        self.header.addWidget(self.title_label)
        self.header.addStretch(1)

        layout.addLayout(self.header)
        layout.addWidget(editor, 1)
        self.editor = editor

    def add_header_widget(self, widget: QWidget) -> None:
        self.header.addWidget(widget)


class ForgeWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None, history: History | None = None):
        super().__init__()
        self.settings = settings or Settings()
        self.history = history or History(limit=self.settings.get("history_limit", 40))
        self.tray = None
        self.detection = detect("")
        self.action_buttons: dict[str, QPushButton] = {}
        self.sections: list[tuple[str, QPushButton, QWidget, list]] = []
        self.collapsed: dict[str, bool] = {"通用": True}
        self._input_dirty = False
        self._last_action_id: str | None = None
        self._titlebar_applied = False

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(180)
        self._debounce.timeout.connect(self.refresh_detection)

        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._restore_status)

        self._build_ui()
        self._wire_shortcuts()
        self._apply_theme()
        self._restore_geometry()
        self.refresh_detection()

    # ------------------------------------------------------------ 构建界面

    def _build_ui(self) -> None:
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("editor.ico"))))
        self.setMinimumSize(880, 560)

        root = QWidget()
        root.setObjectName("Root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())

        body = QSplitter(Qt.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(6)

        self.input_panel = Panel("输入", CodeEdit())
        self.input = self.input_panel.editor
        self.input.setPlaceholderText("把要加工的内容贴进来，或按 Ctrl+Alt+Space 从剪贴板抓取")
        self.input_chars = QLabel("0 字符")
        self.input_chars.setObjectName("Hint")
        paste_button = self._header_button("从剪贴板", self.grab_clipboard, "Ctrl+L")
        clear_button = self._header_button("清空", self.clear_input)
        self.input_panel.add_header_widget(self.input_chars)
        self.input_panel.add_header_widget(paste_button)
        self.input_panel.add_header_widget(clear_button)

        self.output_panel = Panel("输出", CodeEdit(read_only=True))
        self.output = self.output_panel.editor
        self.output.setPlaceholderText("选一个动作，结果会出现在这里")
        self.output_chars = QLabel("")
        self.output_chars.setObjectName("Hint")
        self.output_panel.add_header_widget(self.output_chars)

        body.addWidget(self.input_panel)
        body.addWidget(self._build_action_pane())
        body.addWidget(self.output_panel)
        body.setStretchFactor(0, 1)
        body.setStretchFactor(1, 0)
        body.setStretchFactor(2, 1)
        body.setSizes([480, 176, 480])
        self.splitter = body

        wrapper = QWidget()
        wrapper_layout = QHBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(12, 10, 12, 8)
        wrapper_layout.addWidget(body)
        layout.addWidget(wrapper, 1)
        layout.addWidget(self._build_footer())

        self.setCentralWidget(root)

        self.input.textChanged.connect(self._on_input_changed)
        self.input.focus_changed.connect(lambda active: self._mark_focus(self.input_panel, active))
        self.output.focus_changed.connect(lambda active: self._mark_focus(self.output_panel, active))

    def _header_button(self, text: str, slot, tip: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        if tip:
            button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("Header")
        header.setFixedHeight(52)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 0, 10, 0)
        layout.setSpacing(8)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        title = QLabel("云记")
        title.setObjectName("Title")
        subtitle = QLabel("文本加工台")
        subtitle.setObjectName("Subtitle")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        layout.addLayout(brand)
        layout.addSpacing(12)

        self.badge = QLabel("空")
        self.badge.setObjectName("Badge")
        self.badge.setFixedHeight(22)
        layout.addWidget(self.badge, 0, Qt.AlignVCenter)
        layout.addStretch(1)

        self.pin_button = QPushButton("置顶")
        self.pin_button.setCheckable(True)
        self.pin_button.setChecked(bool(self.settings.get("always_on_top")))
        self.pin_button.setCursor(Qt.PointingHandCursor)
        self.pin_button.setToolTip("窗口始终显示在最前面")
        self.pin_button.toggled.connect(self.toggle_on_top)

        for text, slot, tip in (
            ("打开", self.open_file_dialog, "Ctrl+O 把文件读进输入区"),
            ("保存", self.save_output, "Ctrl+S 把结果存成文件"),
            ("历史", self.show_history, "最近加工过的内容"),
            ("主题", self.toggle_theme, "深色 / 浅色切换"),
        ):
            layout.addWidget(self._header_button(text, slot, tip))
        layout.addWidget(self.pin_button)
        layout.addWidget(self._header_button("设置", self.show_settings))
        return header

    def _build_action_pane(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(180)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(2, 2, 6, 8)
        layout.setSpacing(0)

        self.empty_hint = QLabel("贴入内容后\n\n这里会列出\n能做的加工")
        self.empty_hint.setObjectName("Hint")
        self.empty_hint.setContentsMargins(6, 12, 4, 0)
        layout.addWidget(self.empty_hint)

        for group in transforms.GROUP_ORDER:
            items = [action for action in transforms.ACTIONS if action.group == group]
            if not items:
                continue
            head = QPushButton(group)
            head.setObjectName("SectionHeader")
            head.setProperty("groupName", group)
            head.setCursor(Qt.PointingHandCursor)

            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 4)
            body_layout.setSpacing(1)
            for action in items:
                button = QPushButton(action.label)
                button.setObjectName("Action")
                button.setCursor(Qt.PointingHandCursor)
                button.setToolTip(action.tip or action.label)
                button.clicked.connect(lambda _=False, aid=action.id: self.run_action(aid))
                body_layout.addWidget(button)
                self.action_buttons[action.id] = button

            head.clicked.connect(lambda _=False, g=group, b=body: self._toggle_section(g, b))
            layout.addWidget(head)
            layout.addWidget(body)
            self.sections.append((group, head, body, items))

        layout.addStretch(1)
        scroll.setWidget(container)
        return scroll

    def _build_footer(self) -> QWidget:
        footer = QFrame()
        footer.setObjectName("Footer")
        footer.setFixedHeight(48)
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(16, 0, 12, 0)
        layout.setSpacing(8)

        self.status = QLabel("准备好了")
        self.status.setObjectName("Hint")
        layout.addWidget(self.status, 1)

        self.replace_button = QPushButton("替换回输入")
        self.replace_button.setCursor(Qt.PointingHandCursor)
        self.replace_button.setToolTip("把结果拿回输入区，可以接着加工")
        self.replace_button.clicked.connect(self.output_to_input)
        self.replace_button.setEnabled(False)

        self.copy_button = QPushButton("复制结果")
        self.copy_button.setObjectName("Primary")
        self.copy_button.setCursor(Qt.PointingHandCursor)
        self.copy_button.setToolTip("Ctrl+Shift+C")
        self.copy_button.clicked.connect(self.copy_output)
        self.copy_button.setEnabled(False)

        layout.addWidget(self.replace_button)
        layout.addWidget(self.copy_button)
        return footer

    def _wire_shortcuts(self) -> None:
        bindings = {
            "Ctrl+Return": self.run_recommended,
            "Ctrl+Enter": self.run_recommended,
            "Ctrl+Shift+C": self.copy_output,
            "Ctrl+L": self.grab_clipboard,
            "Ctrl+O": self.open_file_dialog,
            "Ctrl+S": self.save_output,
            "Ctrl+H": self.show_history,
            "Esc": self.hide,
        }
        self._shortcuts = []
        for sequence, slot in bindings.items():
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    # ------------------------------------------------------------ 主题

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet(self.settings.get("theme")))
        colors = theme.tokens(self.settings.get("theme"))
        font = _editor_font()
        for editor in (self.input, self.output):
            editor.setFont(font)
            editor.set_colors(colors)
        self.input.set_language(language_for_kind(self.detection.kind))
        self._apply_title_bar()

    def _apply_title_bar(self) -> None:
        if sys.platform != "win32":
            return
        try:
            handle = int(self.winId())
            value = ctypes.c_int(1 if theme.is_dark(self.settings.get("theme")) else 0)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    handle, attribute, ctypes.byref(value), ctypes.sizeof(value)
                )
                if result == 0:
                    break
        except (AttributeError, OSError, ValueError):
            pass

    def toggle_theme(self) -> None:
        new_theme = "light" if theme.is_dark(self.settings.get("theme")) else "dark"
        self.settings.set("theme", new_theme)
        self.settings.save()
        self._apply_theme()
        self.refresh_detection()

    # ------------------------------------------------------------ 逻辑

    def _on_input_changed(self) -> None:
        self._input_dirty = True
        self.input_chars.setText(f"{len(self.input.toPlainText())} 字符")
        self._debounce.start()

    def refresh_detection(self) -> None:
        text = self.input.toPlainText()
        self.detection = detect(text)
        self.badge.setText(self.detection.label)
        self.badge.setToolTip(self.detection.note or self.detection.label)
        self.input.set_language(language_for_kind(self.detection.kind))
        self._update_actions(self.detection.kind)
        self._restore_status()

    def _update_actions(self, kind: str) -> None:
        if kind == "empty":
            self.empty_hint.setVisible(True)
            for button in self.action_buttons.values():
                button.setVisible(False)
            for _group, head, body, _items in self.sections:
                head.setVisible(False)
                body.setVisible(False)
            return

        self.empty_hint.setVisible(False)
        applicable = {action.id for action in transforms.actions_for(kind)}
        recommended = transforms.recommend(kind)
        recommended_id = recommended.id if recommended else None

        for action_id, button in self.action_buttons.items():
            button.setVisible(action_id in applicable)
            is_recommended = action_id == recommended_id
            if button.property("recommended") != is_recommended:
                button.setProperty("recommended", is_recommended)
                button.style().unpolish(button)
                button.style().polish(button)

        for group, head, body, items in self.sections:
            has_items = any(action.id in applicable for action in items)
            head.setVisible(has_items)
            body.setVisible(has_items and not self.collapsed.get(group, False))
            arrow = "▸" if self.collapsed.get(group, False) else "▾"
            head.setText(f"{group}  {arrow}")

    def _toggle_section(self, group: str, body: QWidget) -> None:
        collapsed = not self.collapsed.get(group, False)
        self.collapsed[group] = collapsed
        body.setVisible(not collapsed)
        head = next(head for name, head, _body, _items in self.sections if name == group)
        head.setText(f"{group}  {'▸' if collapsed else '▾'}")

    def run_action(self, action_id: str) -> None:
        text = self.input.toPlainText()
        if not text.strip():
            self._flash("输入是空的，先贴点东西进来")
            return
        try:
            result = transforms.apply_action(action_id, text)
        except Exception as exc:  # 转换失败要把原因说清楚
            self.output.setPlainText(f"⚠ 处理失败：{exc}")
            self.output.set_language(None)
            self.output_chars.setText("")
            self.replace_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            self._flash(f"处理失败：{exc}", 4000)
            return

        action = transforms.ACTIONS_BY_ID[action_id]
        self._last_action_id = action_id
        self.output.setPlainText(result)
        self.output.set_language(self._language_for(action, result))
        self.output_chars.setText(f"{len(result)} 字符")
        self.replace_button.setEnabled(True)
        self.copy_button.setEnabled(True)
        self.history.add(self.detection.kind, action.label, text, result)
        self._flash(f"已生成 · {action.label} · {len(result)} 字符")

    def _language_for(self, action, result: str) -> str | None:
        stripped = result.lstrip()
        if stripped[:1] in "[{":
            try:
                import json

                json.loads(stripped)
                return "json"
            except ValueError:
                pass
        if action.id in ("json.topython", "py.pretty"):
            return "python"
        if stripped.upper().startswith(
            ("SELECT ", "WITH ", "INSERT ", "UPDATE ", "DELETE ", "CREATE ")
        ):
            return "sql"
        if action.id == "table.tomd":
            return "markdown"
        return None

    def run_recommended(self) -> None:
        action = transforms.recommend(self.detection.kind)
        if action is None:
            self._flash("这类内容还没有推荐动作")
            return
        self.run_action(action.id)

    def copy_output(self) -> None:
        text = self.output.toPlainText()
        if not text:
            self._flash("还没有结果可以复制")
            return
        QApplication.clipboard().setText(text)
        self._flash(f"已复制 {len(text)} 字符到剪贴板")
        if self.settings.get("hide_after_copy"):
            QTimer.singleShot(180, self.hide)

    def output_to_input(self) -> None:
        text = self.output.toPlainText()
        if not text:
            return
        self.input.setPlainText(text)
        self._input_dirty = True
        self.input_chars.setText(f"{len(text)} 字符")
        self.refresh_detection()
        self.input.setFocus()
        self._flash("结果已回填到输入区，可以继续加工")

    def grab_clipboard(self) -> None:
        text = QApplication.clipboard().text()
        if not text:
            self._flash("剪贴板里没有文本")
            return
        if text == self.input.toPlainText():
            self._flash("剪贴板内容已经在输入区了")
            return
        self.input.setPlainText(text)
        self._input_dirty = False
        self.input_chars.setText(f"{len(text)} 字符")
        self.refresh_detection()
        self._flash(f"已抓取 {len(text)} 字符")

    def clear_input(self) -> None:
        self.input.clear()
        self.output.clear()
        self.output_chars.setText("")
        self.replace_button.setEnabled(False)
        self.copy_button.setEnabled(False)
        self._input_dirty = False
        self.refresh_detection()

    def load_path(self, path: str) -> bool:
        try:
            content, encoding = read_text_file_with_fallback(path)
        except OSError as exc:
            self._flash(f"读取失败：{exc}", 4000)
            return False
        self.input.setPlainText(content)
        self._input_dirty = False
        self.input_chars.setText(f"{len(content)} 字符")
        self.refresh_detection()
        self._flash(f"已打开 {Path(path).name}（{encoding}）")
        return True

    def open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开文件到输入区", "", "所有文件 (*)")
        if path:
            self.load_path(path)

    def save_output(self) -> None:
        text = self.output.toPlainText()
        if not text:
            self._flash("还没有结果可以保存")
            return
        suggestion = ""
        if self._last_action_id == "json.pretty":
            suggestion = "result.json"
        elif self._last_action_id == "table.tomd":
            suggestion = "result.md"
        elif self._last_action_id == "table.totsv":
            suggestion = "result.tsv"
        else:
            suggestion = "result.txt"
        path, _ = QFileDialog.getSaveFileName(self, "保存结果", str(Path.home() / suggestion), "所有文件 (*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        except OSError as exc:
            self._flash(f"保存失败：{exc}", 4000)
            return
        self._flash(f"已保存到 {path}")

    # ------------------------------------------------------------ 状态

    def _base_status(self) -> str:
        detection = self.detection
        if detection.kind == "empty":
            return "把内容贴进左边，中间会自动列出能做的加工"
        recommended = transforms.recommend(detection.kind)
        note = f" · {detection.note}" if detection.note else ""
        if recommended:
            return f"识别为 {detection.label}{note} · 建议「{recommended.label}」（Ctrl+Enter）"
        return f"识别为 {detection.label}{note}"

    def _restore_status(self) -> None:
        self.status.setText(self._base_status())

    def _flash(self, message: str, milliseconds: int = 2600) -> None:
        self.status.setText(message)
        self._flash_timer.start(milliseconds)

    def _mark_focus(self, panel: Panel, active: bool) -> None:
        panel.setProperty("focused", "true" if active else "false")
        panel.style().unpolish(panel)
        panel.style().polish(panel)

    # ------------------------------------------------------------ 窗口行为

    def _restore_geometry(self) -> None:
        stored = self.settings.get("window")
        if stored:
            try:
                data = bytes.fromhex(stored)
            except ValueError:
                data = None
            if data and self.restoreGeometry(data):
                return
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        width = min(1120, int(area.width() * 0.72))
        height = min(720, int(area.height() * 0.76))
        self.resize(QSize(width, height))
        self.move(area.center().x() - width // 2, max(40, area.center().y() - height // 2 - 40))

    def _save_geometry(self) -> None:
        self.settings.set("window", bytes(self.saveGeometry()).hex())
        self.settings.set("splitter", self.splitter.sizes())
        self.settings.set("theme", self.settings.get("theme"))
        self.settings.set("always_on_top", bool(self.pin_button.isChecked()))
        self.settings.save()

    def summon(self) -> None:
        if self.settings.get("auto_grab") and not self._input_dirty:
            clipboard = QApplication.clipboard().text()
            if clipboard and clipboard != self.input.toPlainText():
                self.input.setPlainText(clipboard)
                self._input_dirty = False
                self.input_chars.setText(f"{len(clipboard)} 字符")
                self.refresh_detection()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self._apply_title_bar()

    def toggle_visible(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.summon()

    def toggle_on_top(self, checked: bool) -> None:
        flags = self.windowFlags()
        if checked:
            self.setWindowFlags(flags | Qt.WindowStaysOnTopHint)
        else:
            self.setWindowFlags(flags & ~Qt.WindowStaysOnTopHint)
        self.show()
        self._apply_title_bar()
        self.settings.set("always_on_top", bool(checked))
        self.settings.save()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._titlebar_applied:
            self._titlebar_applied = True
            self._apply_title_bar()

    def closeEvent(self, event):  # noqa: N802
        self._save_geometry()
        if self.tray is not None and self.tray.isVisible():
            event.ignore()
            self.hide()
            if not getattr(self, "_told_about_tray", False):
                self._told_about_tray = True
                self.tray.showMessage(
                    APP_TITLE,
                    "已收进托盘。按 Ctrl+Alt+Space 随时呼出。",
                    self.tray.Information,
                    4000,
                )
            return
        event.accept()

    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                self.load_path(url.toLocalFile())
                event.acceptProposedAction()
                return

    # ------------------------------------------------------------ 对话框

    def show_history(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("加工历史")
        dialog.resize(560, 420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 12)

        listing = QListWidget()
        for item in self.history.items:
            entry = QListWidgetItem(f"{item.get('time', '')}  ·  {item.get('action', '')}\n{item.get('preview', '')}")
            entry.setData(Qt.UserRole, item)
            listing.addItem(entry)
        if not self.history.items:
            listing.addItem(QListWidgetItem("还没有记录，加工一次就会出现"))
        layout.addWidget(listing, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("关闭")
        clear_button = buttons.addButton("清空历史", QDialogButtonBox.ActionRole)

        def load_selected() -> None:
            entry = listing.currentItem()
            data = entry.data(Qt.UserRole) if entry else None
            if not data:
                return
            self.input.setPlainText(data.get("input", ""))
            self._input_dirty = True
            self.output.setPlainText(data.get("output", ""))
            self.output.set_language(None)
            self.output_chars.setText(f"{len(data.get('output', ''))} 字符")
            self.replace_button.setEnabled(True)
            self.copy_button.setEnabled(True)
            self.refresh_detection()
            self._flash("已恢复这条记录")
            dialog.accept()

        def clear_history() -> None:
            self.history.clear()
            listing.clear()
            self._flash("历史已清空")
            dialog.accept()

        listing.itemDoubleClicked.connect(lambda _item: load_selected())
        buttons.addButton("恢复这条", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(load_selected)
        buttons.rejected.connect(dialog.reject)
        clear_button.clicked.connect(clear_history)
        layout.addWidget(buttons)
        dialog.exec_()

    def show_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("设置")
        dialog.setMinimumWidth(360)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        auto_grab = QCheckBox("呼出时自动抓取剪贴板")
        auto_grab.setChecked(bool(self.settings.get("auto_grab")))
        hide_after_copy = QCheckBox("复制结果后自动收起窗口")
        hide_after_copy.setChecked(bool(self.settings.get("hide_after_copy")))
        on_top = QCheckBox("窗口置顶")
        on_top.setChecked(bool(self.settings.get("always_on_top")))

        layout.addWidget(auto_grab)
        layout.addWidget(hide_after_copy)
        layout.addWidget(on_top)

        hint = QLabel(
            f"全局快捷键：{self.settings.get('hotkey', 'Ctrl+Alt+Space')}\n"
            "如果被其他程序占用，程序会自动提示，用托盘图标唤出即可。"
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec_() == QDialog.Accepted:
            self.settings.set("auto_grab", auto_grab.isChecked())
            self.settings.set("hide_after_copy", hide_after_copy.isChecked())
            self.settings.save()
            if on_top.isChecked() != self.pin_button.isChecked():
                self.pin_button.setChecked(on_top.isChecked())
            self._flash("设置已保存")

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            "云记 · 文本加工台\n\n"
            "把剪贴板里的东西认出来，再一键变成你要的样子。\n"
            "JSON、SQL、时间戳、URL、Base64、JWT、颜色、表格都能处理。\n\n"
            "Ctrl+Alt+Space 呼出 · Ctrl+Enter 执行建议动作 · Esc 收起",
        )
