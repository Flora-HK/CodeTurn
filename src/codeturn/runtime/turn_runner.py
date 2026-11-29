from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.decision import CallToolDecision, RespondDecision, parse_decision
from codeturn.domain.enums import EventType, PolicyDecision, SessionMode, ToolCallStatus, TurnStatus
from codeturn.domain.errors import SessionNotFound
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage
from codeturn.domain.session import AgentSession
from codeturn.domain.tooling import (
    Observation,
    ToolEvidence,
    ToolExecutionScope,
)
from codeturn.domain.turn import AgentTurn, TurnOutcome, transition_turn
from codeturn.ports.model_provider import ModelProvider
from codeturn.ports.session_store import SessionRepository
from codeturn.runtime.context_pipeline import ContextPipeline
from codeturn.runtime.tools.registry import ToolRuntime


class TurnRunner:
    def __init__(
        self,
        *,
        repository: SessionRepository,
        provider: ModelProvider,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        tool_runtime: ToolRuntime | None = None,
        context_pipeline: ContextPipeline | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._tool_runtime = tool_runtime
        self._context_pipeline = context_pipeline or ContextPipeline()

    async def run(self, session: AgentSession, turn: AgentTurn) -> AgentTurn:
        messages = await self._repository.list_messages(session.id)
        events = await self._repository.list_events(session.id)
        evidence = _evidence_from_events(events)
        tools = (
            self._tool_runtime.definitions
            if self._tool_runtime is not None and session.mode is SessionMode.PROJECT
            else ()
        )
        while turn.current_step < turn.budget.max_steps:
            request = self._context_pipeline.build(
                session,
                messages,
                evidence,
                tools,
                max_output_tokens=turn.budget.max_output_tokens,
            )
            turn = await self._record(
                session,
                turn,
                EventType.MODEL_REQUESTED,
                {
                    "step": turn.current_step,
                    "provider": self._provider.name,
                    "model": self._provider.model,
                },
            )
            try:
                response = await self._provider.decide(request)
            except Exception:
                return await self._fail(
                    session,
                    turn,
                    "MODEL_ERROR",
                    "model provider failed",
                )
            turn = turn.model_copy(
                update={
                    "budget_usage": turn.budget_usage.record_model(
                        input_tokens=response.input_tokens,
                        output_tokens=response.output_tokens,
                        cost=response.cost_usd or Decimal("0"),
                    ),
                    "current_step": turn.current_step + 1,
                    "updated_at": self._clock(),
                }
            )
            turn = await self._record(
                session,
                turn,
                EventType.MODEL_RESPONDED,
                {
                    "step": turn.current_step,
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                    "cost_usd": (
                        str(response.cost_usd)
                        if response.cost_usd is not None
                        else None
                    ),
                },
            )
            try:
                decision = parse_decision(response.content)
            except (ValidationError, ValueError):
                turn = await self._record(
                    session,
                    turn,
                    EventType.DECISION_REJECTED,
                    {
                        "error_code": "ACTION_INVALID",
                        "message": "model output is not a valid decision",
                    },
                )
                return await self._fail(
                    session,
                    turn,
                    "ACTION_INVALID",
                    "invalid model decision",
                )

            if isinstance(decision, RespondDecision):
                return await self._respond(session, turn, decision)

            turn, evidence = await self._call_tool(
                session,
                turn,
                decision,
                evidence,
            )
        return await self._fail(
            session,
            turn,
            "BUDGET_EXHAUSTED",
            "maximum steps reached",
        )

    async def _call_tool(
        self,
        session: AgentSession,
        turn: AgentTurn,
        decision: CallToolDecision,
        evidence: tuple[ToolEvidence, ...],
    ) -> tuple[AgentTurn, tuple[ToolEvidence, ...]]:
        if self._tool_runtime is None or session.mode is not SessionMode.PROJECT:
            turn = await self._record(
                session,
                turn,
                EventType.DECISION_REJECTED,
                {
                    "error_code": "TOOL_DENIED",
                    "tool_name": decision.tool_name,
                    "message": "chat sessions cannot use repository tools",
                },
            )
            return turn, evidence
        tool_call_id = self._id_factory()
        step_id = self._id_factory()
        scope = ToolExecutionScope(
            session_id=session.id,
            turn_id=turn.id,
            tool_call_id=tool_call_id,
            workspace_ref=session.workspace_ref,
            allowed_paths=session.allowed_paths,
            test_command=session.test_command,
        )
        prepared = self._tool_runtime.prepare(decision, scope)
        turn = await self._record(
            session,
            turn,
            EventType.DECISION_RECORDED,
            {
                "decision_type": decision.type,
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "arguments_digest": prepared.arguments_digest,
                "arguments_preview": prepared.arguments_preview,
                "reason": decision.reason,
            },
            step_id=step_id,
        )
        turn = await self._record(
            session,
            turn,
            EventType.POLICY_DECIDED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "decision": prepared.decision.value,
                "reason_code": (
                    prepared.error_code.value
                    if prepared.error_code is not None
                    else prepared.decision.value
                ),
            },
            step_id=step_id,
        )
        if prepared.decision is not PolicyDecision.ALLOW:
            observation = Observation(
                status=ToolCallStatus.DENIED,
                summary=prepared.reason,
                error_code=prepared.error_code,
            )
            turn = await self._record_observation(
                session,
                turn,
                tool_call_id,
                decision.tool_name,
                prepared.arguments_digest,
                observation,
                step_id,
            )
            return turn, (
                *evidence,
                ToolEvidence(
                    tool_call_id=tool_call_id,
                    tool_name=decision.tool_name,
                    arguments_digest=prepared.arguments_digest,
                    observation=observation,
                    recorded_at=self._clock(),
                ),
            )

        turn = await self._record(
            session,
            turn,
            EventType.TOOL_STARTED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "arguments_digest": prepared.arguments_digest,
            },
            step_id=step_id,
        )
        observation = await self._tool_runtime.execute(prepared, scope)
        terminal_type = (
            EventType.TOOL_FINISHED
            if observation.status is ToolCallStatus.SUCCEEDED
            else EventType.TOOL_FAILED
        )
        turn = await self._record(
            session,
            turn,
            terminal_type,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "observation": observation.model_dump(mode="json"),
                "duration_ms": observation.duration_ms,
            },
            step_id=step_id,
        )
        turn = await self._record_observation(
            session,
            turn,
            tool_call_id,
            decision.tool_name,
            prepared.arguments_digest,
            observation,
            step_id,
        )
        item = ToolEvidence(
            tool_call_id=tool_call_id,
            tool_name=decision.tool_name,
            arguments_digest=prepared.arguments_digest,
            observation=observation,
            recorded_at=self._clock(),
        )
        return turn, (*evidence, item)

    async def _respond(
        self,
        session: AgentSession,
        turn: AgentTurn,
        decision: RespondDecision,
    ) -> AgentTurn:
        turn = await self._record(
            session,
            turn,
            EventType.DECISION_RECORDED,
            {"decision_type": decision.type},
        )
        assistant = AssistantMessage(
            message_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            content=decision.content,
            event_sequence=await self._next_sequence(session.id),
            created_at=self._clock(),
        )
        turn = await self._record(
            session,
            turn,
            EventType.ASSISTANT_MESSAGE_RECORDED,
            {
                "message_id": str(assistant.message_id),
                "content": assistant.content,
            },
            message=assistant,
        )
        completed_at = self._clock()
        completed = transition_turn(
            turn,
            TurnStatus.COMPLETED,
            at=completed_at,
            expected_version=turn.version,
            outcome=TurnOutcome(summary=decision.content),
        )
        completed = completed.model_copy(
            update={"last_event_sequence": await self._next_sequence(session.id)}
        )
        current_session = await self._require_session(session.id)
        updated_session = current_session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": completed.last_event_sequence,
                "updated_at": completed_at,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            sequence=completed.last_event_sequence,
            type=EventType.TURN_COMPLETED,
            created_at=completed_at,
            payload={
                "summary": decision.content,
                "test_status": "UNKNOWN",
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=completed,
        )
        return completed

    async def _record_observation(
        self,
        session: AgentSession,
        turn: AgentTurn,
        tool_call_id: UUID,
        tool_name: str,
        digest: str,
        observation: Observation,
        step_id: UUID,
    ) -> AgentTurn:
        turn = turn.model_copy(
            update={
                "tool_call_count": turn.tool_call_count + 1,
                "budget_usage": turn.budget_usage.model_copy(
                    update={
                        "tool_calls_completed": (
                            turn.budget_usage.tool_calls_completed + 1
                        )
                    }
                ),
            }
        )
        return await self._record(
            session,
            turn,
            EventType.OBSERVATION_RECORDED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": tool_name,
                "arguments_digest": digest,
                "observation": observation.model_dump(mode="json"),
            },
            step_id=step_id,
        )

    async def _record(
        self,
        session: AgentSession,
        turn: AgentTurn,
        event_type: EventType,
        payload: dict[str, object],
        *,
        message: AssistantMessage | None = None,
        step_id: UUID | None = None,
    ) -> AgentTurn:
        current_session = await self._require_session(session.id)
        now = self._clock()
        sequence = current_session.last_event_sequence + 1
        updated_session = current_session.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        updated_turn = turn.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            step_id=step_id,
            sequence=sequence,
            type=event_type,
            created_at=now,
            payload=payload,
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=updated_turn,
            message=message,
        )
        return updated_turn

    async def _fail(
        self,
        session: AgentSession,
        turn: AgentTurn,
        failure_code: str,
        summary: str,
    ) -> AgentTurn:
        current_session = await self._require_session(session.id)
        now = self._clock()
        failed = transition_turn(
            turn,
            TurnStatus.FAILED,
            at=now,
            expected_version=turn.version,
            failure_code=failure_code,
        )
        sequence = current_session.last_event_sequence + 1
        failed = failed.model_copy(update={"last_event_sequence": sequence})
        updated_session = current_session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            sequence=sequence,
            type=EventType.TURN_FAILED,
            created_at=now,
            payload={"error_code": failure_code, "summary": summary},
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=failed,
        )
        return failed

    async def _next_sequence(self, session_id: UUID) -> int:
        session = await self._require_session(session_id)
        return session.last_event_sequence + 1

    async def _require_session(self, session_id: UUID) -> AgentSession:
        session = await self._repository.get_session(session_id)
        if session is None:
            raise SessionNotFound("session was not found")
        return session


def _evidence_from_events(events: tuple[SessionEvent, ...]) -> tuple[ToolEvidence, ...]:
    evidence: list[ToolEvidence] = []
    for event in events:
        if event.type is not EventType.OBSERVATION_RECORDED:
            continue
        payload = event.payload
        try:
            observation = Observation.model_validate(payload["observation"])
            evidence.append(
                ToolEvidence(
                    tool_call_id=UUID(str(payload["tool_call_id"])),
                    tool_name=str(payload["tool_name"]),
                    arguments_digest=str(payload["arguments_digest"]),
                    observation=observation,
                    recorded_at=event.created_at,
                )
            )
        except (KeyError, ValueError, ValidationError):
            continue
    return tuple(evidence)
