from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemoryScope,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)

NOW = datetime(2026, 12, 11, 15, tzinfo=UTC)
MEMORY_ID = UUID(int=91_001)
EVENT_ID = UUID(int=91_002)


def memory_values(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "memory_id": MEMORY_ID,
        "revision": 1,
        "namespace": "user/local-operator",
        "kind": MemoryKind.PROJECT_FACT,
        "content": "The public API must remain stable.",
        "content_hash": "a" * 64,
        "source_kind": MemorySourceKind.EXPLICIT_USER,
        "source_event_ids": (EVENT_ID,),
        "source_artifact_ids": (),
        "source_hashes": ("b" * 64,),
        "valid_from": NOW,
        "valid_to": None,
        "supersedes": (),
        "superseded_by": None,
        "verification": MemoryVerification.USER_CONFIRMED,
        "sensitivity": MemorySensitivity.PROJECT_PRIVATE,
        "status": MemoryStatus.ADMITTED,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def test_memory_record_requires_source_and_scope() -> None:
    record = MemoryRecord(**memory_values())

    assert record.namespace == "user/local-operator"
    assert record.source_event_ids
    assert record.status is MemoryStatus.ADMITTED
    assert {scope.value for scope in MemoryScope} == {
        "USER",
        "PROJECT",
        "SESSION",
        "AGENT",
    }


@pytest.mark.parametrize(
    "overrides",
    (
        {"source_event_ids": ()},
        {"source_hashes": ()},
        {"content_hash": "not-a-sha256"},
        {"valid_to": NOW - timedelta(seconds=1)},
        {"valid_from": NOW.replace(tzinfo=None)},
    ),
)
def test_memory_record_rejects_invalid_provenance_or_validity(
    overrides: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        MemoryRecord(**memory_values(**overrides))


def test_memory_status_lifecycle_is_explicit() -> None:
    assert {status.value for status in MemoryStatus} == {
        "ADMITTED",
        "SUPERSEDED",
        "REVOKED",
        "EXPIRED",
    }
