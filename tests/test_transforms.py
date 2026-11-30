"""转换动作测试（不依赖 Qt）。"""

import json
import re

import pytest

from yunji import transforms
from yunji.transforms import apply_action, display_width


SAMPLE_JSON = '{"b":2,"a":{"c":[1,2]},"ok":true,"none":null}'


def test_registry_is_consistent():
    assert len(transforms.ACTIONS) == len(transforms.ACTIONS_BY_ID)
    for action in transforms.ACTIONS:
        assert action.group in transforms.GROUP_ORDER, action.id
        assert callable(action.func)


def test_actions_for_gives_specific_first():
    first = transforms.actions_for("json")[0]
    assert first.id == "json.pretty"
    assert transforms.actions_for("empty")[0].kinds == ()


def test_recommend_follows_preferred_table():
    assert transforms.recommend("json").id == "json.pretty"
    assert transforms.recommend("sql").id == "sql.format"
    assert transforms.recommend("color").id == "color.convert"


def test_json_pretty_and_minify():
    pretty = apply_action("json.pretty", SAMPLE_JSON)
    assert "\n" in pretty and "    " in pretty
    assert "云" not in pretty or True
    assert json.loads(pretty) == json.loads(SAMPLE_JSON)
    assert "\n" not in apply_action("json.minify", SAMPLE_JSON)


def test_json_pretty_keeps_chinese():
    assert "云记" in apply_action("json.pretty", '{"name":"云记"}')


def test_json_sort_keys():
    result = apply_action("json.sort", SAMPLE_JSON)
    assert result.index('"a"') < result.index('"b"') < result.index('"ok"')


def test_json_to_python_literal():
    result = apply_action("json.topython", '{"ok":true,"v":null,"l":[1,2]}')
    assert "True" in result and "None" in result
    assert "ok: True" in result


def test_json_to_csv():
    result = apply_action("json.tocsv", '[{"a":1,"b":2},{"a":3,"b":4}]')
    assert result.splitlines() == ["a,b", "1,2", "3,4"]


def test_json_keys():
    result = apply_action("json.keys", '{"a":{"b":1},"c":[{"d":2}]}')
    assert "a.b" in result and "c[0].d" in result


def test_jsonl_to_array():
    result = apply_action("jsonl.array", '{"a":1}\n{"a":2}')
    assert json.loads(result) == [{"a": 1}, {"a": 2}]


def test_python_to_json():
    assert json.loads(apply_action("py.tojson", "{'a': 1, 'b': True, 'c': None}")) == {
        "a": 1,
        "b": True,
        "c": None,
    }


def test_url_actions():
    assert apply_action("url.decode", "https://a.com/?q=%E4%BD%A0%E5%A5%BD") == "https://a.com/?q=你好"
    params = apply_action("url.params", "https://a.com/s?q=1&x=2")
    assert "q" in params and "x" in params and "主机" in params
    cleaned = apply_action("url.strip", "https://a.com/s?q=1&utm_source=wx&spm=9")
    assert "utm_source" not in cleaned and "q=1" in cleaned


def test_timestamp_actions():
    local = apply_action("ts.local", "1767000000")
    assert local.startswith("2025-") or local.startswith("2026-")
    assert "+08:00" in apply_action("ts.iso", "1767000000") or apply_action(
        "ts.iso", "1767000000"
    ).endswith(":00")
    assert apply_action("ts.toggle", "1767000000") == "1767000000000"
    assert apply_action("ts.toggle", "1767000000000") == "1767000000"


def test_datetime_to_timestamp():
    result = apply_action("dt.tots", "2026-11-30T14:23:05+08:00")
    assert "1796019785" in result
    assert "1796019785000" in result


def test_base64_roundtrip():
    encoded = apply_action("b64.encode", "云记 hello")
    assert apply_action("b64.decode", encoded) == "云记 hello"


def test_base64_smart_formats_json():
    encoded = apply_action("b64.encode", '{"a":1}')
    assert apply_action("b64.smart", encoded).startswith("{\n")


def test_jwt_decode():
    token = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJzdWIiOiIxMjMiLCJleHAiOjE3NjcyMjg4MDB9."
        "abc123"
    )
    result = apply_action("jwt.decode", token)
    assert "HS256" in result and "Payload" in result and "未校验签名" in result


def test_sql_format():
    sql = "select a,b from t where x=1 and y='q' order by a desc"
    result = apply_action("sql.format", sql)
    lines = result.splitlines()
    assert lines[0].startswith("SELECT")
    assert any(line.startswith("FROM") for line in lines)
    assert any("ORDER BY" in line for line in lines)
    assert " and " not in result


def test_sql_minify():
    assert "\n" not in apply_action("sql.minify", "SELECT a\nFROM t\nWHERE x = 1")


def test_color_convert():
    result = apply_action("color.convert", "#A4DDD3")
    assert "HEX   #A4DDD3" in result
    assert "rgb(164, 221, 211)" in result
    assert "hsl(" in result


def test_color_scale():
    lines = apply_action("color.scale", "#A4DDD3").splitlines()
    assert len(lines) == 5
    assert all(line.startswith("#") for line in lines)


def test_table_actions():
    csv_text = "name,qty\napple,3\npear,5"
    assert json.loads(apply_action("table.tojson", csv_text)) == [
        {"name": "apple", "qty": "3"},
        {"name": "pear", "qty": "5"},
    ]
    markdown = apply_action("table.tomd", csv_text)
    assert markdown.splitlines()[0].startswith("| name")
    assert apply_action("table.totsv", csv_text).splitlines()[1] == "apple\t3"


def test_text_actions():
    assert apply_action("text.dedup", "a\nb\na") == "a\nb"
    assert apply_action("text.sort", "b\na") == "a\nb"
    assert apply_action("text.noblank", "a\n\nb") == "a\nb"
    assert apply_action("text.number", "a\nb") == "1  a\n2  b"
    assert apply_action("text.quote", 'a"b') == '"a\\"b"'


def test_text_stats_alignment():
    result = apply_action("text.stats", "你好 world")
    lines = result.splitlines()
    assert len(lines) == 7
    assert "汉字" in lines[2]

    def value_column(line: str) -> int:
        match = re.search(r"[0-9]", line)
        return display_width(line[: match.start()])

    assert len({value_column(line) for line in lines}) == 1


def test_extract_actions():
    assert apply_action("text.urls", "见 https://a.com/x 和 https://a.com/x") == "https://a.com/x"
    assert apply_action("text.emails", "a@b.com c@d.com") == "a@b.com\nc@d.com"


def test_numbers_stats():
    result = apply_action("nums.stats", "1 2 3 4")
    assert "合计  10" in result and "均值  2.5" in result


def test_errors_are_explicit():
    with pytest.raises(ValueError):
        apply_action("json.pretty", "{bad}")
    with pytest.raises(ValueError):
        apply_action("json.pretty", "")
    with pytest.raises(ValueError):
        apply_action("nope", "x")
