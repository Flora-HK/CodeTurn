import base64
import json
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from repairpilot.ports.run_store import RunCursor


def encode_run_cursor(cursor: RunCursor) -> str:
    payload = json.dumps(
        {
            "version": 1,
            "updated_at": cursor.updated_at.astimezone(UTC).isoformat(),
            "run_id": str(cursor.run_id),
        },
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_run_cursor(value: str) -> RunCursor:
    if not value or len(value) > 512:
        raise ValueError("cursor is invalid")
    padding = "=" * (-len(value) % 4)
    try:
        decoded = base64.urlsafe_b64decode(value + padding)
        parsed = json.loads(decoded.decode("ascii"))
        if not isinstance(parsed, dict):
            raise ValueError("cursor version is invalid")
        payload = cast(dict[str, object], parsed)
        if payload.get("version") != 1:
            raise ValueError("cursor version is invalid")
        updated_at = datetime.fromisoformat(str(payload["updated_at"]))
        if updated_at.tzinfo is None or updated_at.utcoffset() is None:
            raise ValueError("cursor timestamp must be timezone-aware")
        run_id = UUID(str(payload["run_id"]))
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("cursor is invalid") from exc
    return RunCursor(updated_at=updated_at.astimezone(UTC), run_id=run_id)
