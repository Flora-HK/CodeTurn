from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.runtime.turn_runner import _pending_request_context_changed

NOW = datetime(2026, 12, 11, 14, tzinfo=UTC)
SESSION_ID = UUID(int=81_001)
TURN_ID = UUID(int=81_002)
STEP_ID = UUID(int=81_003)


def requested(summary_manifest_hash: str | None) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=82_001),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=STEP_ID,
        sequence=1,
        type=EventType.MODEL_REQUESTED,
        created_at=NOW,
        payload={
            "request_generation": 1,
            "context_manifest": {
                "summary_manifest_hash": summary_manifest_hash,
            },
        },
    )


def test_pending_request_detects_summary_activated_after_crash() -> None:
    assert _pending_request_context_changed(requested(None), "a" * 64) is True


def test_pending_request_matches_recorded_summary_generation() -> None:
    assert _pending_request_context_changed(requested("a" * 64), "a" * 64) is False
