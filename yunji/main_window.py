"""主窗口：默认是文本查看器，加工台作为可展开的右侧边栏。"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from PyQt5.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PyQt5.QtGui import QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .settings import History, Settings
from .viewer import FileViewer
from .workbench import WorkbenchPanel

APP_TITLE = "云记 · 文本查看器"
DRAWER_WIDTH = 380


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: Settings | None = None,
        history: History | None = None,
        parent: QWidget | None = None,
        restore_state: bool = True,
    ):
        super().__init__(parent)
        self.settings = settings or Settings()
        self.history = history or History(limit=self.settings.get("history_limit", 40))
        # 被别的程序（SeisY 之类）内嵌时关掉状态恢复：不要带着上次的加工台抽屉、
        # 窗口位置和置顶标记冒出来，尤其别自动抓剪贴板。
        self.restore_state = bool(restore_state)
        self.tray = None
        self.hotkey = None
        self._titlebar_applied = False

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._restore_status)

        self._build_ui()
        self._wire_shortcuts()
        self._apply_theme()
        if self.restore_state:
            self._restore_geometry()
            self._restore_drawer()
        else:
            # 内嵌场景：抽屉一律收起，且不写回 settings 里用户自己的偏好
            self.drawer.setVisible(False)
        self._restore_status()

    # ------------------------------------------------------------ 界面

    def _build_ui(self) -> None:
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("editor.ico"))))
        self.setMinimumSize(880, 560)

        root = QWidget()
        root.setObjectName("Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(12, 10, 12, 8)
        body_layout.setSpacing(0)

        self.viewer = FileViewer()
        self.viewer.status.connect(self.flash)
        self.viewer.add_header_widget(self.viewer.make_button("打开", self.viewer.open_dialog, "Ctrl+O"))
        self.viewer.add_header_widget(self.viewer.make_button("重载", self.viewer.reload, "F5"))
        self.viewer.add_header_widget(self.viewer.make_button("查找", self.viewer.show_find, "Ctrl+F"))
        self.viewer.add_header_widget(self.viewer.make_button("跳转", self.viewer.goto_line, "Ctrl+G"))
        self.wrap_button = self.viewer.make_button("换行", self._toggle_wrap, "Ctrl+Shift+W")
        self.wrap_button.setCheckable(True)
        self.wrap_button.setChecked(True)
        self.viewer.add_header_widget(self.wrap_button)
        self.viewer.add_header_widget(
            self.viewer.make_button("加工选中", self._use_selection, "把选中的文字送进加工台")
        )

        body_layout.addWidget(self.viewer, 1)
        body_layout.addWidget(self._build_strip())

        self.drawer = WorkbenchPanel(self.settings, self.history)
        self.drawer.setFixedWidth(DRAWER_WIDTH)
        self.drawer.status.connect(self.flash)
        self.drawer.close_requested.connect(lambda: self.set_drawer_open(False))
        self.drawer.request_selection.connect(self._use_selection)
        body_layout.addWidget(self.drawer)

        outer.addWidget(body, 1)
        self.setCentralWidget(root)

        self.status_bar = QStatusBar()
        self.status_label = QLabel("就绪")
        self.status_label.setObjectName("Hint")
        self.status_bar.addWidget(self.status_label, 1)
        self.setStatusBar(self.status_bar)

        self.setAcceptDrops(True)

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("Header")
        header.setFixedHeight(52)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 0, 10, 0)
        layout.setSpacing(6)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        title = QLabel("云记")
        title.setObjectName("Title")
        subtitle = QLabel("文本查看器")
        subtitle.setObjectName("Subtitle")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        layout.addLayout(brand)
        layout.addStretch(1)

        for text, slot, tip in (
            ("历史", self.show_history, "最近加工过的内容"),
            ("主题", self.toggle_theme, "深色 / 浅色切换"),
        ):
            layout.addWidget(self._button(text, slot, tip))

        self.pin_button = QPushButton("置顶")
        self.pin_button.setCheckable(True)
        self.pin_button.setChecked(bool(self.restore_state and self.settings.get("always_on_top")))
        self.pin_button.setCursor(Qt.PointingHandCursor)
        self.pin_button.setToolTip("窗口始终显示在最前面")
        self.pin_button.toggled.connect(self.toggle_on_top)
        layout.addWidget(self.pin_button)
        layout.addWidget(self._button("设置", self.show_settings))
        return header

    def _button(self, text: str, slot, tip: str = "") -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        if tip:
            button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _build_strip(self) -> QWidget:
        strip = QFrame()
        strip.setObjectName("Strip")
        strip.setFixedWidth(28)
        layout = QVBoxLayout(strip)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)

        self.strip_button = QPushButton("加\n工\n台")
        self.strip_button.setObjectName("StripButton")
        self.strip_button.setCursor(Qt.PointingHandCursor)
        self.strip_button.setToolTip("展开 / 收起加工台（Ctrl+B）")
        self.strip_button.clicked.connect(lambda: self.set_drawer_open(not self.drawer.isVisible()))

        layout.addStretch(1)
        layout.addWidget(self.strip_button)
        layout.addStretch(1)
        return strip

    # ------------------------------------------------------------ 抽屉

    def _restore_drawer(self) -> None:
        self.set_drawer_open(bool(self.settings.get("drawer_open")))

    def set_drawer_open(self, opened: bool, grab: bool = False) -> None:
        self.drawer.setVisible(bool(opened))
        self.strip_button.setText("收\n起" if opened else "加\n工\n台")
        if self.restore_state:
            self.settings.set("drawer_open", bool(opened))
            self.settings.save()
        if opened:
            self.drawer.refresh_detection()
            if grab:
                self.drawer.grab_clipboard()
            elif not self.drawer.input_dirty and not self.drawer.input.toPlainText():
                clipboard = QApplication.clipboard().text()
                if clipboard:
                    self.drawer.set_input(clipboard, focus=False)
            self.drawer.input.setFocus()

    def _use_selection(self) -> None:
        text = self.viewer.selection()
        if not text.strip():
            self.flash("先在查看器里选中要处理的文字")
            return
        self.drawer.set_input(text, focus=False)
        self.set_drawer_open(True)
        self.flash(f"已取用选中内容 {len(text)} 字符")

    # ------------------------------------------------------------ 主题

    def _apply_theme(self) -> None:
        # 只给自己上样式。以前写的是 app.setStyleSheet()，内嵌进 SeisY 时会把
        # 宿主整个应用的 QSS 顶掉：工具栏尺寸变化、出现白色方块都是这么来的。
        self.setStyleSheet(theme.stylesheet(self.settings.get("theme")))
        colors = theme.tokens(self.settings.get("theme"))
        self.viewer.editor.set_colors(colors)
        self.drawer.apply_colors(colors)
        self._apply_title_bar()

    def _apply_title_bar(self) -> None:
        if sys.platform != "win32":
            return
        try:
            handle = int(self.winId())
            value = ctypes.c_int(1 if theme.is_dark(self.settings.get("theme")) else 0)
            for attribute in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    handle, attribute, ctypes.byref(value), ctypes.sizeof(value)
                ) == 0:
                    break
        except (AttributeError, OSError, ValueError):
            pass

    def toggle_theme(self) -> None:
        new_theme = "light" if theme.is_dark(self.settings.get("theme")) else "dark"
        self.settings.set("theme", new_theme)
        self.settings.save()
        self._apply_theme()
        self.flash(f"已切换到{'浅色' if new_theme == 'light' else '深色'}主题")

    # ------------------------------------------------------------ 快捷键

    def _wire_shortcuts(self) -> None:
        bindings = {
            "Ctrl+O": self.viewer.open_dialog,
            "Ctrl+F": self.viewer.show_find,
            "Ctrl+G": self.viewer.goto_line,
            "F5": self.viewer.reload,
            "Ctrl+B": lambda: self.set_drawer_open(not self.drawer.isVisible()),
            "Ctrl+L": lambda: self.set_drawer_open(True, grab=True),
            "Ctrl+Shift+W": self._toggle_wrap,
            "Ctrl+Shift+C": self.drawer.copy_output,
            "Ctrl+Return": self.drawer.run_recommended,
            "Esc": self._on_escape,
        }
        self._shortcuts = []
        for sequence, slot in bindings.items():
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    def _toggle_wrap(self) -> None:
        self.wrap_button.setChecked(not self.wrap_button.isChecked())
        self.viewer.toggle_wrap(self.wrap_button.isChecked())

    def _on_escape(self) -> None:
        if self.viewer.find_bar.isVisible():
            self.viewer.find_bar.close_bar()
            return
        if self.drawer.isVisible():
            self.set_drawer_open(False)
            return
        self.hide()

    # ------------------------------------------------------------ 文件

    def open_path(self, path) -> bool:
        target = os.fspath(path)
        if os.path.isdir(target):
            self.viewer.notice("这是一个目录，请打开具体文件")
            self.flash("这是一个目录，请拖入具体文件")
            return False
        if not os.path.exists(target):
            self.viewer.notice(f"找不到文件：{target}")
            self.flash(f"文件不存在：{target}")
            return False
        ok = self.viewer.load(target)
        if not ok and not self.viewer.path:
            self.viewer.notice(f"打不开 {Path(target).name}，详见窗口底部提示")
        return ok

    # ------------------------------------------------------------ 状态

    def _restore_status(self) -> None:
        if self.viewer.path:
            self.status_label.setText(f"{Path(self.viewer.path).name} · Ctrl+B 打开加工台")
        else:
            self.status_label.setText("没有打开文件时，`Ctrl+B` 也能唤出加工台处理剪贴板内容")

    def flash(self, message: str, milliseconds: int = 3200) -> None:
        self.status_label.setText(message)
        self._status_timer.start(milliseconds)

    # ------------------------------------------------------------ 窗口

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
        width = min(1180, int(area.width() * 0.76))
        height = min(760, int(area.height() * 0.8))
        self.resize(QSize(width, height))
        self.move(area.center().x() - width // 2, max(30, area.center().y() - height // 2 - 30))

    def _save_geometry(self) -> None:
        if not self.restore_state:
            return  # 内嵌窗口的位置/置顶不该写回独立运行时的偏好
        self.settings.set("window", bytes(self.saveGeometry()).hex())
        self.settings.set("always_on_top", bool(self.pin_button.isChecked()))
        self.settings.save()

    def summon(self, grab: bool = False) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._apply_title_bar()
        if grab:
            self.set_drawer_open(True, grab=True)
        elif not self.viewer.path:
            self.viewer.editor.setFocus()

    def toggle_visible(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.summon()

    def show_workbench(self) -> None:
        self.summon(grab=False)
        self.set_drawer_open(True, grab=True)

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

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        # Windows 上设置 DWM 深色标题栏后，最大化/还原偶尔会让客户区整块不重绘
        # （表现为一片白，切主题才恢复）。状态变化后强制整棵子树重画一次兜底。
        if event.type() == QEvent.WindowStateChange:
            QTimer.singleShot(0, self._repaint_all)

    def _repaint_all(self) -> None:
        self._apply_title_bar()
        self.update()
        for widget in self.findChildren(QWidget):
            widget.update()

    def closeEvent(self, event):  # noqa: N802
        self._save_geometry()
        if self.tray is not None and self.tray.isVisible():
            event.ignore()
            self.hide()
            if not getattr(self, "_told_about_tray", False):
                self._told_about_tray = True
                self.tray.showMessage(
                    APP_TITLE, "已收进托盘，随时可以从托盘图标唤回。", self.tray.Information, 4000
                )
            return
        event.accept()

    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                self.open_path(url.toLocalFile())
                event.acceptProposedAction()
                return

    # ------------------------------------------------------------ 对话框

    def show_history(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("加工历史")
        dialog.resize(580, 430)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 12)

        listing = QListWidget()
        for item in self.history.items:
            entry = QListWidgetItem(
                f"{item.get('time', '')}  ·  {item.get('action', '')}\n{item.get('preview', '')}"
            )
            entry.setData(Qt.UserRole, item)
            listing.addItem(entry)
        if not self.history.items:
            listing.addItem(QListWidgetItem("还没有记录，加工一次就会出现"))
        layout.addWidget(listing, 1)

        def restore() -> None:
            entry = listing.currentItem()
            data = entry.data(Qt.UserRole) if entry else None
            if not data:
                return
            self.set_drawer_open(True)
            self.drawer.set_input(data.get("input", ""), focus=False)
            self.drawer.output.setPlainText(data.get("output", ""))
            self.drawer.output.set_language(None)
            self.drawer.output_chars.setText(f"{len(data.get('output', ''))} 字符")
            self.drawer.replace_button.setEnabled(True)
            self.drawer.copy_button.setEnabled(True)
            self.flash("已恢复这条记录")
            dialog.accept()

        def clear_history() -> None:
            self.history.clear()
            listing.clear()
            self.flash("历史已清空")
            dialog.accept()

        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("关闭")
        clear_button = buttons.addButton("清空历史", QDialogButtonBox.ActionRole)
        buttons.addButton("恢复这条", QDialogButtonBox.AcceptRole)
        listing.itemDoubleClicked.connect(lambda _item: restore())
        buttons.accepted.connect(restore)
        buttons.rejected.connect(dialog.reject)
        clear_button.clicked.connect(clear_history)
        layout.addWidget(buttons)
        dialog.exec_()

    def show_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("设置")
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        auto_grab = QCheckBox("展开加工台时自动抓取剪贴板")
        auto_grab.setChecked(bool(self.settings.get("auto_grab")))
        on_top = QCheckBox("窗口置顶")
        on_top.setChecked(bool(self.settings.get("always_on_top")))

        layout.addWidget(auto_grab)
        layout.addWidget(on_top)

        hint = QLabel(
            f"全局快捷键：{self.settings.get('hotkey', 'Ctrl+Alt+Space')}（呼出并抓取剪贴板）\n"
            "Ctrl+B 展开加工台 · Ctrl+F 查找 · Ctrl+G 跳行 · Ctrl+Shift+W 换行"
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
            self.settings.set("always_on_top", on_top.isChecked())
            self.settings.save()
            if on_top.isChecked() != self.pin_button.isChecked():
                self.pin_button.setChecked(on_top.isChecked())
            self.flash("设置已保存")

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于",
            "云记 · 文本查看器\n\n"
            "默认是文件查看器：行号、语法高亮、查找、跳转、缩放。\n"
            "右侧「加工台」可展开，识别剪贴板内容并一键转换：\n"
            "JSON、SQL、时间戳、URL、Base64、JWT、颜色、表格都能处理。\n\n"
            "Ctrl+Alt+Space 呼出加工台 · Ctrl+B 展开 / 收起 · Esc 退回",
        )
