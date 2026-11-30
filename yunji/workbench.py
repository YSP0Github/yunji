"""加工台：抓取 / 识别 / 转换 / 输出，收在侧边栏里。"""

from __future__ import annotations

import json

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import transforms
from .detectors import detect
from .highlighters import language_for_kind
from .settings import History, Settings
from .viewer import CodeEdit


class WorkbenchPanel(QFrame):
    status = pyqtSignal(str)
    close_requested = pyqtSignal()
    request_selection = pyqtSignal()

    def __init__(self, settings: Settings, history: History, parent=None):
        super().__init__(parent)
        self.setObjectName("Drawer")
        self.settings = settings
        self.history = history

        self.detection = detect("")
        self.action_buttons: dict[str, QPushButton] = {}
        self.sections: list[tuple[str, QPushButton, QWidget, list]] = []
        self.collapsed: dict[str, bool] = {"通用": True}
        self._input_dirty = False
        self._last_action_id: str | None = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(160)
        self._debounce.timeout.connect(self.refresh_detection)

        self._build()
        self.refresh_detection()

    # ------------------------------------------------------------ 构建

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("加工台")
        title.setObjectName("PanelTitle")
        self.badge = QLabel("空")
        self.badge.setObjectName("Badge")
        self.badge.setFixedHeight(22)
        close_button = QPushButton("×")
        close_button.setObjectName("Small")
        close_button.setCursor(Qt.PointingHandCursor)
        close_button.setToolTip("收起加工台（Ctrl+B）")
        close_button.clicked.connect(self.close_requested.emit)
        header.addWidget(title)
        header.addWidget(self.badge, 0, Qt.AlignVCenter)
        header.addStretch(1)
        header.addWidget(close_button)
        outer.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        toolbar.addWidget(self._small("从剪贴板抓取", self.grab_clipboard, "Ctrl+L"))
        toolbar.addWidget(self._small("用选中内容", self.request_selection.emit, "把查看器里选中的文字拿过来"))
        toolbar.addWidget(self._small("清空", self.clear_input))
        toolbar.addStretch(1)
        outer.addLayout(toolbar)

        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)

        self.input = CodeEdit(read_only=False, numbers=False)
        self.input.setPlaceholderText("粘贴或抓取要加工的文本")
        self.input.textChanged.connect(self._on_input_changed)
        splitter.addWidget(self._block("原始内容", self.input))

        splitter.addWidget(self._build_actions())
        splitter.addWidget(self._build_output())
        splitter.setSizes([120, 300, 180])
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setStretchFactor(2, 2)
        outer.addWidget(splitter, 1)

    def _small(self, text: str, slot, tip: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Small")
        button.setCursor(Qt.PointingHandCursor)
        if tip:
            button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _block(self, title: str, editor: CodeEdit) -> QWidget:
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(3)
        label = QLabel(title)
        label.setObjectName("Hint")
        layout.addWidget(label)
        layout.addWidget(editor, 1)
        return wrapper

    def _build_actions(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("ActionPane")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 6, 6)
        layout.setSpacing(0)

        self.empty_hint = QLabel("贴入内容后\n这里会列出能做的加工")
        self.empty_hint.setObjectName("Hint")
        self.empty_hint.setContentsMargins(4, 10, 4, 0)
        layout.addWidget(self.empty_hint)

        for group in transforms.GROUP_ORDER:
            items = [action for action in transforms.ACTIONS if action.group == group]
            if not items:
                continue
            head = QPushButton(group)
            head.setObjectName("SectionHeader")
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

    def _build_output(self) -> QWidget:
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel("结果")
        label.setObjectName("Hint")
        self.output_chars = QLabel("")
        self.output_chars.setObjectName("Hint")
        self.replace_button = self._small("替换回输入", self.output_to_input)
        self.replace_button.setEnabled(False)
        self.copy_button = QPushButton("复制")
        self.copy_button.setObjectName("Primary")
        self.copy_button.setCursor(Qt.PointingHandCursor)
        self.copy_button.setToolTip("复制结果（Ctrl+Shift+C）")
        self.copy_button.clicked.connect(self.copy_output)
        self.copy_button.setEnabled(False)
        row.addWidget(label)
        row.addWidget(self.output_chars)
        row.addStretch(1)
        row.addWidget(self.replace_button)
        row.addWidget(self.copy_button)
        layout.addLayout(row)

        self.output = CodeEdit(read_only=True, numbers=False)
        self.output.setPlaceholderText("选一个动作，结果会出现在这里")
        layout.addWidget(self.output, 1)
        return wrapper

    # ------------------------------------------------------------ 主题

    def apply_colors(self, colors: dict) -> None:
        for editor in (self.input, self.output):
            editor.set_colors(colors)
        self.input.set_language(language_for_kind(self.detection.kind))

    # ------------------------------------------------------------ 逻辑

    def _on_input_changed(self) -> None:
        self._input_dirty = True
        self._debounce.start()

    def refresh_detection(self) -> None:
        self.detection = detect(self.input.toPlainText())
        self.badge.setText(self.detection.label)
        self.badge.setToolTip(self.detection.note or self.detection.label)
        self.input.set_language(language_for_kind(self.detection.kind))
        self._update_actions(self.detection.kind)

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
            collapsed = self.collapsed.get(group, False)
            head.setVisible(has_items)
            body.setVisible(has_items and not collapsed)
            head.setText(f"{group}  {'▸' if collapsed else '▾'}")

    def _toggle_section(self, group: str, body: QWidget) -> None:
        collapsed = not self.collapsed.get(group, False)
        self.collapsed[group] = collapsed
        body.setVisible(not collapsed)
        for name, head, _body, _items in self.sections:
            if name == group:
                head.setText(f"{group}  {'▸' if collapsed else '▾'}")
                break

    # ------------------------------------------------------------ 动作

    def run_action(self, action_id: str) -> None:
        text = self.input.toPlainText()
        if not text.strip():
            self.status.emit("加工台里还没有内容")
            return
        try:
            result = transforms.apply_action(action_id, text)
        except Exception as exc:
            self.output.setPlainText(f"⚠ 处理失败：{exc}")
            self.output.set_language(None)
            self.output_chars.setText("")
            self.replace_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            self.status.emit(f"处理失败：{exc}")
            return

        action = transforms.ACTIONS_BY_ID[action_id]
        self._last_action_id = action_id
        self.output.setPlainText(result)
        self.output.set_language(self._language_for(action, result))
        self.output_chars.setText(f"{len(result)} 字符")
        self.replace_button.setEnabled(True)
        self.copy_button.setEnabled(True)
        self.history.add(self.detection.kind, action.label, text, result)
        self.status.emit(f"已生成 · {action.label} · {len(result)} 字符")

    def _language_for(self, action, result: str) -> str | None:
        stripped = result.lstrip()
        if stripped[:1] in "[{":
            try:
                json.loads(stripped)
                return "json"
            except ValueError:
                pass
        if action.id in ("json.topython", "py.pretty"):
            return "python"
        if stripped.upper().startswith(("SELECT ", "WITH ", "INSERT ", "UPDATE ", "DELETE ", "CREATE ")):
            return "sql"
        if action.id == "table.tomd":
            return "markdown"
        return None

    def run_recommended(self) -> None:
        action = transforms.recommend(self.detection.kind)
        if action is None:
            self.status.emit("这类内容还没有推荐动作")
            return
        self.run_action(action.id)

    def copy_output(self) -> None:
        text = self.output.toPlainText()
        if not text:
            self.status.emit("还没有结果可以复制")
            return
        QApplication.clipboard().setText(text)
        self.status.emit(f"已复制 {len(text)} 字符到剪贴板")

    def output_to_input(self) -> None:
        text = self.output.toPlainText()
        if not text:
            return
        self.input.setPlainText(text)
        self._input_dirty = True
        self.refresh_detection()
        self.input.setFocus()
        self.status.emit("结果已回填，可以接着加工")

    def grab_clipboard(self) -> None:
        text = QApplication.clipboard().text()
        if not text:
            self.status.emit("剪贴板里没有文本")
            return
        self.set_input(text)
        self.status.emit(f"已抓取 {len(text)} 字符")

    def set_input(self, text: str, focus: bool = True) -> None:
        self.input.setPlainText(text)
        self._input_dirty = False
        self.refresh_detection()
        if focus:
            self.input.setFocus()

    def clear_input(self) -> None:
        self.input.clear()
        self.output.clear()
        self.output_chars.setText("")
        self.replace_button.setEnabled(False)
        self.copy_button.setEnabled(False)
        self._input_dirty = False
        self.refresh_detection()

    @property
    def input_dirty(self) -> bool:
        return self._input_dirty
