from codeturn.domain.tool_intent import (
    canonical_tool_intent,
    merge_line_ranges,
    range_is_covered,
)


def test_search_result_limits_do_not_change_canonical_intent() -> None:
    first = canonical_tool_intent(
        "search_code",
        {
            "query": "  RepairPilot  ",
            "path": "./src",
            "glob": "**/*.py",
            "case_sensitive": False,
            "max_results": 100,
        },
    )
    second = canonical_tool_intent(
        "search_code",
        {
            "query": "repairpilot",
            "path": "src",
            "glob": "**/*.py",
            "case_sensitive": False,
            "max_results": 200,
        },
    )

    assert first.intent_key == second.intent_key
    assert first.max_results == 100
    assert second.max_results == 200


def test_test_target_order_does_not_change_canonical_intent() -> None:
    first = canonical_tool_intent(
        "run_tests",
        {"targets": ["tests/test_b.py", "tests/test_a.py"]},
    )
    second = canonical_tool_intent(
        "run_tests",
        {"targets": ["tests/test_a.py", "tests/test_b.py"]},
    )

    assert first.intent_key == second.intent_key
    assert first.deduplicable


def test_line_ranges_merge_and_cover_read_intent() -> None:
    ranges = merge_line_ranges(
        (
            (1, 20),
            (10, 30),
            (40, 50),
            (31, 39),
        )
    )

    assert ranges == ((1, 50),)
    assert range_is_covered(10, 25, ranges)
    assert not range_is_covered(10, 51, ranges)
