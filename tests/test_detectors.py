"""内容识别测试（不依赖 Qt）。"""

from yunji.detectors import detect


def test_empty():
    assert detect("").kind == "empty"
    assert detect("   \n\t ").kind == "empty"


def test_json_object_and_array():
    assert detect('{"a": 1}').kind == "json"
    assert detect('[1, 2, 3]').kind == "json"
    assert "2 个键" in detect('{"a": 1, "b": 2}').note


def test_broken_json_is_flagged():
    assert detect('{"a": 1,, }').kind == "json_broken"
    assert detect("[1, 2").kind == "json_broken"


def test_python_literal():
    detection = detect("{'a': 1, 'b': True, 'c': None}")
    assert detection.kind == "python_literal"


def test_jsonl():
    detection = detect('{"a": 1}\n{"a": 2}\n{"a": 3}')
    assert detection.kind == "jsonl"
    assert "3 行" in detection.note


def test_url_and_url_list():
    assert detect("https://example.com/a?b=1").kind == "url"
    assert detect("https://a.com\nhttps://b.com").kind == "url_list"


def test_timestamp_requires_plausible_range():
    assert detect("1767000000").kind == "timestamp"
    assert detect("1767000000000").kind == "timestamp"
    # 手机号不是时间戳
    assert detect("13812345678").kind != "timestamp"
    assert detect("123456789").kind != "timestamp"


def test_datetime():
    assert detect("2026-11-30T14:23:05+08:00").kind == "datetime"
    assert detect("2026-11-30 14:23:05").kind == "datetime"


def test_base64():
    assert detect("eyJuYW1lIjoi5LqR6K6wIn0=").kind == "base64"
    # 普通单词不能误判
    assert detect("hello").kind == "text"


def test_jwt():
    token = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJzdWIiOiIxMjMiLCJleHAiOjE3NjcyMjg4MDB9."
        "abc123"
    )
    assert detect(token).kind == "jwt"


def test_sql():
    assert detect("select * from t where a = 1").kind == "sql"
    assert detect("  WITH c AS (SELECT 1) SELECT * FROM c").kind == "sql"


def test_color():
    assert detect("#A4DDD3").kind == "color"
    assert detect("#abc").kind == "color"
    assert detect("rgb(164, 221, 211)").kind == "color"


def test_uuid():
    assert detect("3f2504e0-4f89-11d3-9a0c-0305e82c3301").kind == "uuid"


def test_csv_and_markdown_table():
    assert detect("name,qty\napple,3\npear,5").kind == "csv"
    assert detect("| a | b |\n| --- | --- |\n| 1 | 2 |").kind == "markdown_table"


def test_numbers():
    assert detect("1 2 3.5 4").kind == "numbers"


def test_plain_text_is_fallback():
    detection = detect("随便写点什么 English words")
    assert detection.kind == "text"
    assert "字符" in detection.note
