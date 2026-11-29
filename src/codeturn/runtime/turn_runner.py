from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.decision import CallToolDecision, RespondDecision, parse_decision
from codeturn.domain.enums import EventType, TurnStatus
from codeturn.domain.errors import SessionNotFound
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn, TurnOutcome, transition_turn
from codeturn.ports.model_provider import ModelProvider
from codeturn.ports.session_store import SessionRepository
from codeturn.runtime.context_pipeline import ContextPipeline


class TurnRunner:
    def __init__(
        self,
        *,
        repository: SessionRepository,
        provider: ModelProvider,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        context_pipeline: ContextPipeline | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._context_pipeline = context_pipeline or ContextPipeline()

    async def run(self, session: AgentSession, turn: AgentTurn) -> AgentTurn:
        messages = await self._repository.list_messages(session.id)
        request = self._context_pipeline.build_chat(
            session,
            messages,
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
            return await self._fail(session, turn, "MODEL_ERROR", "model provider failed")

        usage = turn.budget_usage.record_model(
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost=response.cost_usd or Decimal("0"),
        )
        turn = turn.model_copy(
            update={
                "budget_usage": usage,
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
                "cost_usd": str(response.cost_usd) if response.cost_usd is not None else None,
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
            return await self._fail(session, turn, "ACTION_INVALID", "invalid model decision")

        if isinstance(decision, CallToolDecision):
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
            return await self._fail(
                session,
                turn,
                "TOOL_DENIED",
                "chat session cannot call a repository tool",
            )

        assert isinstance(decision, RespondDecision)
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
            step_id=None,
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

    async def _record(
        self,
        session: AgentSession,
        turn: AgentTurn,
        event_type: EventType,
        payload: dict[str, object],
        *,
        message: AssistantMessage | None = None,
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
            step_id=self._id_factory(),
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
