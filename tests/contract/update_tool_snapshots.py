import json
from pathlib import Path

from tests.contract.tool_snapshot import (
    build_tool_catalog_snapshot,
    build_tool_schema_snapshot,
)

SCHEMA_DIR = Path(__file__).parent / "schemas"


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    payloads = {
        "tool.schema.json": build_tool_schema_snapshot(),
        "tool_catalog.schema.json": build_tool_catalog_snapshot(),
    }
    for filename, payload in payloads.items():
        content = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        (SCHEMA_DIR / filename).write_text(
            f"{content}\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
