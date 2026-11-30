"""程序入口：文本查看器 + 可展开的加工台，托盘常驻、全局热键、单实例。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__
from .hotkey import GlobalHotkey
from .main_window import APP_TITLE, MainWindow
from .settings import History, Settings

ICON_PATH = Path(__file__).with_name("editor.ico")
SERVER_NAME = "yunji-viewer"

try:  # 单实例依赖 QtNetwork，缺失时降级为允许多开
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
except ImportError:  # pragma: no cover
    QLocalServer = None
    QLocalSocket = None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yunji", description="云记 · 文本查看器（内含加工台）")
    parser.add_argument("paths", nargs="*", help="要打开的文件；已打开窗口时会把文件送过去")
    parser.add_argument("--version", action="version", version=f"yunji {__version__}")
    parser.add_argument("--classic", action="store_true", help="改为启动旧版纯文本编辑器")
    parser.add_argument("--no-hotkey", action="store_true", help="不注册全局快捷键")
    parser.add_argument("--hidden", action="store_true", help="启动时不显示窗口，只留托盘")
    parser.add_argument("--workbench", action="store_true", help="启动时直接展开加工台")
    return parser


def _send_to_running(message: str) -> bool:
    """把消息交给已运行的实例；返回是否成功。"""
    if QLocalSocket is None:
        return False
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(300):
        return False
    socket.write(message.encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def _start_server(window: MainWindow):
    if QLocalServer is None:
        return None
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        return None

    def dispatch(payload: bytes) -> None:
        for line in payload.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("open "):
                window.open_path(line[5:].strip())
                window.summon()
            else:
                window.summon()

    def handle() -> None:
        connection = server.nextPendingConnection()
        if connection is None:
            return
        buffer = bytearray()

        def read() -> None:
            buffer.extend(bytes(connection.readAll()))

        connection.readyRead.connect(read)
        connection.disconnected.connect(lambda: dispatch(bytes(buffer)))
        read()

    server.newConnection.connect(handle)
    return server


def _build_tray(app: QApplication, window: MainWindow) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QSystemTrayIcon(QIcon(str(ICON_PATH)), app)
    tray.setToolTip(APP_TITLE)

    menu = QMenu()
    menu.addAction("显示查看器").triggered.connect(lambda: window.summon())
    menu.addAction("打开文件…").triggered.connect(window.viewer.open_dialog)
    menu.addAction("加工台（抓取剪贴板）").triggered.connect(window.show_workbench)
    menu.addSeparator()
    menu.addAction("加工历史").triggered.connect(
        lambda: (window.summon(), window.show_history())
    )
    menu.addAction("关于").triggered.connect(window.show_about)
    menu.addSeparator()
    menu.addAction("退出").triggered.connect(lambda: _quit(app, window))

    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: window.summon() if reason == QSystemTrayIcon.DoubleClick else None
    )
    tray.show()
    window.tray = tray
    return tray


def _quit(app: QApplication, window: MainWindow) -> None:
    window._save_geometry()
    if window.hotkey is not None:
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

    first_path = next((p for p in args.paths if os.path.isfile(p)), None)
    message = f"open {os.path.abspath(first_path)}" if first_path else "show"
    if _send_to_running(message + "\n"):
        return 0

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Yunji")
    app.setQuitOnLastWindowClosed(False)

    settings = Settings()
    history = History(limit=settings.get("history_limit", 40))
    window = MainWindow(settings=settings, history=history)

    server = _start_server(window)

    hotkey = GlobalHotkey(window.show_workbench, settings.get("hotkey", "Ctrl+Alt+Space"))
    registered = False if args.no_hotkey else hotkey.register(app)
    window.hotkey = hotkey

    tray = _build_tray(app, window)

    if first_path:
        window.open_path(first_path)
    if args.workbench:
        window.set_drawer_open(True, grab=bool(settings.get("auto_grab")))

    if not args.hidden:
        window.show()

    if not registered and tray is not None:
        tray.showMessage(
            APP_TITLE,
            f"全局快捷键 {settings.get('hotkey')} 注册失败（可能被占用），双击托盘图标即可呼出。",
            QSystemTrayIcon.Warning,
            5000,
        )

    app._yunji_server = server  # 防止被回收
    app._yunji_window = window
    return app.exec_()


def open_viewer(path: str | None = None) -> int:
    """给别的程序（例如 SeisY）调用的入口：打开一个文件进查看器。"""
    return main([path] if path else [])


if __name__ == "__main__":
    raise SystemExit(main())
