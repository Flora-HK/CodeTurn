import json
from pathlib import Path

from tests.contract.schema_adapters import SNAPSHOT_ADAPTERS

SCHEMA_DIR = Path(__file__).parent / "schemas"


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for filename, adapter in SNAPSHOT_ADAPTERS.items():
        content = json.dumps(
            adapter.json_schema(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        (SCHEMA_DIR / filename).write_text(
            f"{content}\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
