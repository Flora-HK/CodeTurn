from codeturn.application.session_titles import parse_generated_title


def test_parse_generated_title_cleans_json() -> None:
    assert parse_generated_title(
        '{"title":"  修复登录\\n流程  "}'
    ) == "修复登录 流程"


def test_parse_generated_title_rejects_empty_or_invalid_values() -> None:
    assert parse_generated_title('{"title":"   "}') is None
    assert parse_generated_title("not json") is None
