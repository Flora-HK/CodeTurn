from datetime import UTC, datetime, timedelta
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.observability import project_event_metrics

NOW = datetime(2026, 12, 5, 19, tzinfo=UTC)
SESSION_ID = UUID(int=1601)
TURN_ID = UUID(int=1602)


def event(sequence: int, event_type: EventType, payload: dict) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=1700 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        sequence=sequence,
        type=event_type,
        created_at=NOW + timedelta(milliseconds=sequence),
        payload=payload,
    )


def test_repository_event_metrics_include_build_search_degrade_and_latency() -> None:
    metrics = project_event_metrics(
        (
            event(1, EventType.REPOSITORY_INDEX_STARTED, {}),
            event(
                2,
                EventType.REPOSITORY_INDEX_READY,
                {"index_id": "index-1", "file_count": 10, "chunk_count": 20},
            ),
            event(
                3,
                EventType.REPOSITORY_SEARCH_PERFORMED,
                {
                    "duration_ms": 40,
                    "hit_count": 5,
                    "no_result": True,
                    "candidate_counts": {
                        "bm25": 40,
                        "code_dense": 40,
                        "multilingual_dense": 40,
                        "rrf": 30,
                    },
                },
            ),
            event(
                4,
                EventType.REPOSITORY_SEARCH_DEGRADED,
                {"missing_channels": ["rerank"]},
            ),
        )
    )

    assert metrics.repository.index_builds_started == 1
    assert metrics.repository.index_builds_ready == 1
    assert metrics.repository.index_files == 10
    assert metrics.repository.index_chunks == 20
    assert metrics.repository.searches == 1
    assert metrics.repository.hits == 5
    assert metrics.repository.degraded == 1
    assert metrics.repository.no_results == 1
    assert metrics.repository.candidate_counts["bm25"] == 40
    assert metrics.repository.missing_channels["rerank"] == 1
    assert metrics.repository.query_latency_ms.p50_ms == 40
