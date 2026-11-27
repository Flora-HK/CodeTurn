import json
from pathlib import Path

from tests.contract.tool_snapshot import (
    build_tool_catalog_snapshot,
    build_tool_schema_snapshot,
)

SCHEMA_DIR = Path(__file__).parent / "schemas"


def test_tool_schema_and_catalog_snapshots_are_current() -> None:
    expected_schema = json.loads((SCHEMA_DIR / "tool.schema.json").read_text(encoding="utf-8"))
    expected_catalog = json.loads(
        (SCHEMA_DIR / "tool_catalog.schema.json").read_text(encoding="utf-8")
    )
    assert build_tool_schema_snapshot() == expected_schema
    assert build_tool_catalog_snapshot() == expected_catalog


def test_tool_snapshots_do_not_contain_host_paths_or_secrets() -> None:
    content = (SCHEMA_DIR / "tool.schema.json").read_text(encoding="utf-8")
    assert "E:\\\\Projects" not in content
    assert "API_TOKEN" not in content
