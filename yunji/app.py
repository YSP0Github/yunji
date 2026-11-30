"""程序入口：托盘常驻 + 全局热键 + 单实例。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__
from .hotkey import GlobalHotkey
from .main_window import APP_TITLE, ForgeWindow
from .settings import History, Settings

ICON_PATH = Path(__file__).with_name("editor.ico")
SERVER_NAME = "yunji-forge"

try:  # 单实例依赖 QtNetwork，缺失时降级为允许多开
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
except ImportError:  # pragma: no cover
    QLocalServer = None
    QLocalSocket = None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yunji", description="云记 · 文本加工台")
    parser.add_argument("paths", nargs="*", help="启动时读入输入区的一个或多个文件")
    parser.add_argument("--version", action="version", version=f"yunji {__version__}")
    parser.add_argument("--classic", action="store_true", help="改为启动旧版纯文本编辑器")
    parser.add_argument("--no-hotkey", action="store_true", help="不注册全局快捷键")
    parser.add_argument("--hidden", action="store_true", help="启动时不显示窗口，只留托盘")
    return parser


def _notify_existing_instance() -> bool:
    """已有实例在跑就唤醒它并返回 True。"""
    if QLocalSocket is None:
        return False
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show\n")
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def _start_server(window: ForgeWindow):
    if QLocalServer is None:
        return None
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        return None

    def handle() -> None:
        connection = server.nextPendingConnection()
        if connection is None:
            return
        connection.readyRead.connect(lambda: connection.readAll())
        window.summon()

    server.newConnection.connect(handle)
    return server


def _build_tray(app: QApplication, window: ForgeWindow) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(QIcon(str(ICON_PATH)), app)
    tray.setToolTip(f"{APP_TITLE}（{window.settings.get('hotkey')}）")

    menu = QMenu()
    show_action = menu.addAction("显示加工台")
    show_action.triggered.connect(window.summon)
    grab_action = menu.addAction("从剪贴板抓取")
    grab_action.triggered.connect(lambda: (window.summon(), window.grab_clipboard()))
    menu.addSeparator()
    history_action = menu.addAction("加工历史")
    history_action.triggered.connect(lambda: (window.summon(), window.show_history()))
    about_action = menu.addAction("关于")
    about_action.triggered.connect(window.show_about)
    menu.addSeparator()
    quit_action = menu.addAction("退出")
    quit_action.triggered.connect(lambda: _quit(app, window))

    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: window.summon() if reason == QSystemTrayIcon.DoubleClick else None
    )
    tray.show()
    window.tray = tray
    return tray


def _quit(app: QApplication, window: ForgeWindow) -> None:
    window._save_geometry()
    if getattr(window, "hotkey", None) is not None:
        window.hotkey.unregister()
    window.tray = None
    window.close()
    app.quit()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.classic:
        from .editor import cli_editor

        cli_editor(args.paths)
        return 0

    if _notify_existing_instance():
        return 0

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Yunji")
    app.setQuitOnLastWindowClosed(False)

    settings = Settings()
    history = History(limit=settings.get("history_limit", 40))
    window = ForgeWindow(settings=settings, history=history)

    server = _start_server(window)

    hotkey = GlobalHotkey(window.toggle_visible, settings.get("hotkey", "Ctrl+Alt+Space"))
    hotkey_registered = False if args.no_hotkey else hotkey.register(app)
    window.hotkey = hotkey

    tray = _build_tray(app, window)

    for path in args.paths:
        if Path(path).is_file():
            window.load_path(path)
            break

    if not args.hidden:
        window.show()

    if not hotkey_registered and tray is not None:
        tray.showMessage(
            APP_TITLE,
            f"全局快捷键 {settings.get('hotkey')} 注册失败（可能被占用），双击托盘图标即可呼出。",
            QSystemTrayIcon.Warning,
            5000,
        )

    app._yunji_server = server  # 防止被回收
    app._yunji_window = window
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
