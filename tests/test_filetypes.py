"""文件后缀识别测试（不依赖 Qt）。"""

from yunji.filetypes import language_for_path, suffix_of


def test_suffix_of():
    assert suffix_of("a/b/c.py") == ".py"
    assert suffix_of(r"C:\data\run.log") == ".log"
    assert suffix_of("README") == ""
    assert suffix_of("") == ""


def test_language_for_path():
    assert language_for_path("a.py") == "python"
    assert language_for_path("a.json") == "json"
    assert language_for_path("a.sql") == "sql"
    assert language_for_path("a.md") == "markdown"
    assert language_for_path("a.yaml") == "yaml"
    assert language_for_path("a.yml") == "yaml"
    assert language_for_path("a.INI") == "ini"
    assert language_for_path("run.log") == "log"
    assert language_for_path("a.txt") is None
    assert language_for_path(None) is None
