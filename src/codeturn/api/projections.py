from typing import cast

from codeturn.api.schemas import (
    ArtifactResponse,
    EventResponse,
    ExecutionPlanResponse,
    MessageResponse,
    SessionDetailResponse,
    SessionResponse,
    TurnResponse,
)
from codeturn.application.execution_projection import ExecutionPlanProjection
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import Message
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn


def session_response(session: AgentSession) -> SessionResponse:
    return SessionResponse(
        id=session.id,
        mode=session.mode,
        title=session.title,
        repository_ref=session.repository_ref,
        base_commit=session.base_commit,
        workspace_state=(
            session.workspace_ref.state if session.workspace_ref is not None else None
        ),
        status=session.status,
        active_turn_id=session.active_turn_id,
        session_context_artifact_id=session.session_context_artifact_id,
        last_event_sequence=session.last_event_sequence,
        version=session.version,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def turn_response(turn: AgentTurn) -> TurnResponse:
    return TurnResponse(
        id=turn.id,
        session_id=turn.session_id,
        user_message_id=turn.user_message_id,
        status=turn.status,
        base_commit=turn.base_commit,
        result_commit=turn.result_commit,
        current_step=turn.current_step,
        tool_call_count=turn.tool_call_count,
        last_event_sequence=turn.last_event_sequence,
        budget=turn.budget,
        budget_usage=turn.budget_usage,
        pending_approval=(
            turn.pending_approval.model_dump(mode="json")
            if turn.pending_approval is not None
            else None
        ),
        outcome=turn.outcome.model_dump(mode="json") if turn.outcome is not None else None,
        failure_code=turn.failure_code,
        version=turn.version,
        created_at=turn.created_at,
        updated_at=turn.updated_at,
        completed_at=turn.completed_at,
    )


def message_response(message: Message) -> MessageResponse:
    return MessageResponse(
        message_id=message.message_id,
        session_id=message.session_id,
        turn_id=message.turn_id,
        role=message.role,
        content=message.content,
        event_sequence=message.event_sequence,
        created_at=message.created_at,
    )


def session_detail_response(
    session: AgentSession,
    *,
    turns: tuple[AgentTurn, ...],
    messages: tuple[Message, ...],
) -> SessionDetailResponse:
    base = session_response(session)
    return SessionDetailResponse(
        **base.model_dump(),
        latest_turn=turn_response(turns[-1]) if turns else None,
        messages=tuple(message_response(message) for message in messages),
    )


def event_response(event: SessionEvent) -> EventResponse:
    payload = _public_event_payload(event)
    return EventResponse(
        event_id=event.event_id,
        session_id=event.session_id,
        turn_id=event.turn_id,
        step_id=event.step_id,
        sequence=event.sequence,
        type=event.type,
        schema_version=event.schema_version,
        created_at=event.created_at,
        payload=payload,
        causation_id=event.causation_id,
        correlation_id=event.correlation_id,
        trace_id=event.correlation_id,
    )


def _public_event_payload(event: SessionEvent) -> dict[str, object]:
    payload = dict(event.payload)
    if event.type.value == "DECISION_RECORDED":
        payload.pop("arguments", None)
    elif event.type.value == "ASSISTANT_MESSAGE_RECORDED":
        payload.pop("content", None)
    elif event.type.value in {
        "TOOL_FINISHED",
        "TOOL_FAILED",
        "OBSERVATION_RECORDED",
    }:
        observation_value = payload.get("observation")
        if isinstance(observation_value, dict):
            observation = cast(dict[str, object], observation_value)
            public_observation: dict[str, object] = {
                key: observation.get(key)
                for key in (
                    "status",
                    "artifact_refs",
                    "truncated",
                    "duration_ms",
                    "error_code",
                    "made_progress",
                )
                if key in observation
            }
            if payload.get("tool_name") == "search_repository":
                structured = observation.get("structured_data")
                if isinstance(structured, dict):
                    public_observation["repository_search"] = _public_repository_search(
                        cast(dict[str, object], structured)
                    )
            payload["observation"] = public_observation
    elif event.type.value in {"MEMORY_ADMITTED", "MEMORY_REVOKED"}:
        public_memory: dict[str, object] = {}
        for key in (
            "memory_id",
            "namespace",
            "kind",
            "status",
            "source_event_ids",
            "revision",
            "updated_at",
        ):
            if key in payload:
                public_memory[key] = cast(object, payload[key])
        payload = public_memory
    return payload


def _public_repository_search(data: dict[str, object]) -> dict[str, object]:
    public: dict[str, object] = {
        key: data.get(key)
        for key in (
            "strategy",
            "index_id",
            "degraded",
            "no_result",
            "missing_channels",
            "candidate_counts",
            "index_file_count",
            "index_chunk_count",
            "index_decision",
            "invalid_reference_count",
        )
        if key in data
    }
    raw_hits = data.get("hits")
    if isinstance(raw_hits, list):
        public["hits"] = [
            {
                key: hit.get(key)
                for key in (
                    "path",
                    "start_line",
                    "end_line",
                    "symbol",
                    "bm25_rank",
                    "code_dense_rank",
                    "multilingual_dense_rank",
                    "rrf_score",
                    "rerank_score",
                    "artifact_id",
                )
                if key in hit
            }
            for raw_hit in cast(list[object], raw_hits)
            if isinstance(raw_hit, dict)
            for hit in (cast(dict[str, object], raw_hit),)
        ]
    return public


def execution_plan_response(plan: ExecutionPlanProjection) -> ExecutionPlanResponse:
    return ExecutionPlanResponse.model_validate(plan.model_dump())


def artifact_response(artifact: ArtifactRef) -> ArtifactResponse:
    return ArtifactResponse(
        artifact_id=artifact.artifact_id,
        session_id=artifact.session_id,
        turn_id=artifact.turn_id,
        kind=artifact.kind,
        media_type=artifact.media_type,
        size_bytes=artifact.size_bytes,
        sha256=artifact.sha256,
        created_at=artifact.created_at,
    )
