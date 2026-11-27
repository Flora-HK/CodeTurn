import json
from pathlib import Path

from tests.contract.schema_adapters import SNAPSHOT_ADAPTERS

SCHEMA_DIR = Path(__file__).parent / "schemas"


def test_protocol_schema_snapshots_are_current() -> None:
    for filename, adapter in SNAPSHOT_ADAPTERS.items():
        expected = json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))
        assert adapter.json_schema() == expected
