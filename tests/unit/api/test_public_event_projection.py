from datetime import UTC, datetime
from uuid import UUID

from codeturn.api.projections import event_response
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent


def event(
    event_type: EventType,
    payload: dict,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=1),
        session_id=UUID(int=2),
        turn_id=UUID(int=3),
        step_id=UUID(int=4),
        sequence=1,
        type=event_type,
        created_at=datetime(2026, 12, 5, 10, tzinfo=UTC),
        payload=payload,
    )


def test_event_projection_redacts_model_text_arguments_and_tool_output() -> None:
    assistant = event_response(
        event(
            EventType.ASSISTANT_MESSAGE_RECORDED,
            {"message_id": str(UUID(int=10)), "content": "private model response"},
        )
    )
    decision = event_response(
        event(
            EventType.DECISION_RECORDED,
            {
                "decision_type": "CALL_TOOL",
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "arguments": {"path": "private.txt"},
                "arguments_preview": {"path": "private.txt"},
            },
        )
    )
    observation = event_response(
        event(
            EventType.OBSERVATION_RECORDED,
            {
                "tool_call_id": str(UUID(int=11)),
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "private file content",
                    "structured_data": {"content": "secret"},
                    "artifact_refs": [str(UUID(int=12))],
                    "truncated": False,
                    "duration_ms": 10,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        )
    )

    assert "content" not in assistant.payload
    assert "arguments" not in decision.payload
    assert decision.payload["arguments_preview"] == {"path": "private.txt"}
    assert "summary" not in observation.payload["observation"]
    assert "structured_data" not in observation.payload["observation"]
    assert observation.payload["observation"]["artifact_refs"] == [str(UUID(int=12))]


def test_repository_search_projection_exposes_bounded_evidence_without_preview() -> None:
    repository = event_response(
        event(
            EventType.TOOL_FINISHED,
            {
                "tool_call_id": str(UUID(int=20)),
                "tool_name": "search_repository",
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "found one chunk",
                    "structured_data": {
                        "strategy": "hybrid+rerank",
                        "index_id": "index-1",
                        "degraded": False,
                        "no_result": False,
                        "missing_channels": [],
                        "candidate_counts": {"bm25": 5, "rrf": 3},
                        "hits": [
                            {
                                "path": "src/service.py",
                                "start_line": 10,
                                "end_line": 14,
                                "symbol": "run",
                                "preview": "private source text",
                                "artifact_id": str(UUID(int=21)),
                            }
                        ],
                    },
                    "artifact_refs": [str(UUID(int=21))],
                },
            },
        )
    )

    evidence = repository.payload["observation"]["repository_search"]
    assert evidence["strategy"] == "hybrid+rerank"
    assert evidence["no_result"] is False
    assert evidence["hits"][0] == {
        "path": "src/service.py",
        "start_line": 10,
        "end_line": 14,
        "symbol": "run",
        "artifact_id": str(UUID(int=21)),
    }
    assert "private source text" not in str(repository.payload)


def test_memory_event_projection_exposes_only_metadata_whitelist() -> None:
    projected = event_response(
        event(
            EventType.MEMORY_ADMITTED,
            {
                "memory_id": "memory-1",
                "namespace": "user/local-operator",
                "kind": "PROJECT_FACT",
                "status": "ADMITTED",
                "source_event_ids": ["event-1"],
                "revision": 1,
                "updated_at": "2026-12-12T00:00:00+00:00",
                "content": "private memory body",
                "source_hashes": ["a" * 64],
                "prompt": "private prompt",
                "host_path": "C:\\private\\workspace",
                "error_body": "private provider error",
            },
        )
    )

    assert projected.payload == {
        "memory_id": "memory-1",
        "namespace": "user/local-operator",
        "kind": "PROJECT_FACT",
        "status": "ADMITTED",
        "source_event_ids": ["event-1"],
        "revision": 1,
        "updated_at": "2026-12-12T00:00:00+00:00",
    }


def test_public_event_projection_does_not_leak_external_canary() -> None:
    canary = "B03_EXTERNAL_EVENT_CANARY"
    projected = event_response(
        event(
            EventType.OBSERVATION_RECORDED,
            {
                "tool_call_id": str(UUID(int=31)),
                "tool_name": "read_file",
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": canary,
                    "structured_data": {"content": canary},
                    "artifact_refs": [str(UUID(int=32))],
                },
            },
        )
    )

    assert canary not in str(projected.payload)
