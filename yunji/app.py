"""程序入口：文本查看器 + 可展开的加工台，托盘常驻、全局热键、单实例。"""

from __future__ import annotations

if __package__ in (None, ""):  # 支持 `python yunji/app.py` 这种直接跑文件的写法
    import os as _os
    import sys as _sys

    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    __package__ = "yunji"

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


_SERVER = None  # 每个进程只占一次单实例名字，重复调用 create_viewer 不会互相踢掉
_TARGET = None  # 当前接收转发消息的窗口，后建的窗口会接管


def _start_server(window: MainWindow):
    global _SERVER, _TARGET
    _TARGET = window
    if QLocalServer is None:
        return None
    if _SERVER is not None:
        return _SERVER
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        return None
    _SERVER = server

    def dispatch(payload: bytes) -> None:
        target = _TARGET
        if target is None:
            return
        try:
            for line in payload.decode("utf-8", "replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                if line.startswith("open "):
                    target.open_path(line[5:].strip())
                    target.summon()
                else:
                    target.summon()
        except RuntimeError:  # 窗口已被销毁
            pass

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
    """给别的程序（例如 SeisY）调用的入口：打开一个文件进查看器。

    会先尝试交给已运行的云记窗口（立即返回）；没有在跑时自己起一个完整实例并
    进入事件循环，因此本函数会阻塞到窗口关闭。嵌入已有 Qt 事件循环的程序请改用
    :func:`create_viewer`。
    """
    return main([path] if path else [])


def create_viewer(
    path: str | None = None,
    *,
    settings: Settings | None = None,
    history: History | None = None,
    parent=None,
    restore_state: bool = True,
) -> MainWindow:
    """在调用方自己的 Qt 事件循环里创建查看器窗口，不阻塞、不建单实例。

    复用已存在的 ``QApplication``；调用方拿到窗口后自行 ``show()`` 即可。适合
    SeisY 这类本身就是 PyQt 程序的宿主。返回的窗口把 QApplication 和单实例服务
    的引用挂在 ``_yunji_app`` / ``_yunji_server`` 上，避免被回收。
    """
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        app.setApplicationName("Yunji")
        app.setQuitOnLastWindowClosed(False)

    settings = settings or Settings()
    win = MainWindow(
        settings=settings,
        history=history or History(limit=settings.get("history_limit", 40)),
        parent=parent,
        restore_state=restore_state,
    )
    win._yunji_app = app
    win._yunji_server = _start_server(win)
    if path and os.path.isfile(path):
        win.open_path(path)
    return win


if __name__ == "__main__":
    raise SystemExit(main())
