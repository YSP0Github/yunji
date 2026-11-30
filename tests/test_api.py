"""包级公开接口的测试：不创建窗口，因此不需要图形环境。"""

import yunji


def test_version_exposed():
    assert yunji.__version__.count(".") == 2


def test_lazy_attributes_resolve():
    from yunji import app, main_window

    assert yunji.open_viewer is app.open_viewer
    assert yunji.create_viewer is app.create_viewer
    assert yunji.MainWindow is main_window.MainWindow
    assert "create_viewer" in dir(yunji)


def test_unknown_attribute_raises():
    try:
        yunji.not_a_real_name
    except AttributeError as exc:
        assert "not_a_real_name" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("应当抛 AttributeError")


def test_import_does_not_load_qt():
    import subprocess
    import sys
    from pathlib import Path

    code = "import sys, yunji; print('PyQt5' in sys.modules, 'PyQt5.QtWidgets' in sys.modules)"
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=str(root),
    )
    assert out.stdout.strip() == "False False"
