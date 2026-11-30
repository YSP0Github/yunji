"""Yunji 工具集：文本查看器 + 加工台（yunji.app）与经典编辑器（yunji.editor）。

作为库用时只需要一行，PyQt5 在真正创建窗口时才导入：

    >>> import yunji
    >>> win = yunji.create_viewer(r"G:\\data\\run.log")  # 宿主已有 Qt 事件循环
    >>> win.show()

命令行用法见 ``python -m yunji --help``。
"""

from typing import Any

__version__ = "1.1.5"

_LAZY_ATTRS = ("open_viewer", "create_viewer", "MainWindow")

__all__ = ["__version__", *_LAZY_ATTRS]


def __getattr__(name: str) -> Any:
    """按需导入，保证 ``import yunji`` 本身不加载 Qt。"""
    if name in ("open_viewer", "create_viewer"):
        from . import app

        return getattr(app, name)
    if name == "MainWindow":
        from .main_window import MainWindow

        return MainWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(list(globals()) + list(_LAZY_ATTRS)))
