from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.tables import (
    agent_events,
    agent_messages,
    agent_sessions,
    agent_turns,
)
from codeturn.domain.enums import EventType, MessageRole
from codeturn.domain.errors import SessionNotFound, TurnNotFound, VersionConflict
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage, Message, UserMessage
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn
from codeturn.domain.workspace import WorkspaceRef


class PostgresSessionRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create_session(self, session: AgentSession, event: SessionEvent) -> None:
        async with self._session_factory() as db, db.begin():
            await db.execute(insert(agent_sessions).values(self._session_values(session)))
            await db.execute(insert(agent_events).values(self._event_values(event)))

    async def create_started_session(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
        turn: AgentTurn,
        user_message: Message,
    ) -> None:
        async with self._session_factory() as db, db.begin():
            await db.execute(insert(agent_sessions).values(self._session_values(session)))
            await db.execute(insert(agent_turns).values(self._turn_values(turn)))
            await db.execute(
                insert(agent_messages).values(self._message_values(user_message))
            )
            for event in events:
                await db.execute(insert(agent_events).values(self._event_values(event)))

    async def get_session(self, session_id: UUID) -> AgentSession | None:
        async with self._session_factory() as db:
            row = (
                (await db.execute(select(agent_sessions).where(agent_sessions.c.id == session_id)))
                .mappings()
                .one_or_none()
            )
        return self._session_from_row(row) if row is not None else None

    async def list_sessions(self) -> tuple[AgentSession, ...]:
        async with self._session_factory() as db:
            rows = (
                (
                    await db.execute(
                        select(agent_sessions).order_by(
                            agent_sessions.c.updated_at.desc(),
                            agent_sessions.c.id.desc(),
                        )
                    )
                )
                .mappings()
                .all()
            )
        return tuple(self._session_from_row(row) for row in rows)

    async def enqueue_turn(
        self,
        session: AgentSession,
        turn: AgentTurn,
        user_message: Message,
        events: tuple[SessionEvent, ...],
        *,
        expected_version: int,
    ) -> None:
        async with self._session_factory() as db, db.begin():
            result = await db.execute(
                update(agent_sessions)
                .where(
                    agent_sessions.c.id == session.id,
                    agent_sessions.c.version == expected_version,
                )
                .values(self._session_values(session))
                .returning(agent_sessions.c.id)
            )
            if result.first() is None:
                raise VersionConflict("session version conflict")
            await db.execute(insert(agent_turns).values(self._turn_values(turn)))
            await db.execute(insert(agent_messages).values(self._message_values(user_message)))
            for event in events:
                await db.execute(insert(agent_events).values(self._event_values(event)))

    async def apply_event(
        self,
        event: SessionEvent,
        *,
        expected_sequence: int,
        session: AgentSession,
        turn: AgentTurn | None = None,
        message: Message | None = None,
    ) -> None:
        async with self._session_factory() as db, db.begin():
            result = await db.execute(
                update(agent_sessions)
                .where(
                    agent_sessions.c.id == session.id,
                    agent_sessions.c.last_event_sequence == expected_sequence,
                )
                .values(self._session_values(session))
                .returning(agent_sessions.c.id)
            )
            if result.first() is None:
                raise VersionConflict("session event sequence conflict")
            if turn is not None:
                updated = await db.execute(
                    update(agent_turns)
                    .where(agent_turns.c.id == turn.id)
                    .values(self._turn_values(turn))
                    .returning(agent_turns.c.id)
                )
                if updated.first() is None:
                    raise TurnNotFound("turn was not found")
            if message is not None:
                await db.execute(insert(agent_messages).values(self._message_values(message)))
            await db.execute(insert(agent_events).values(self._event_values(event)))

    async def get_turn(self, turn_id: UUID) -> AgentTurn | None:
        async with self._session_factory() as db:
            row = (
                (await db.execute(select(agent_turns).where(agent_turns.c.id == turn_id)))
                .mappings()
                .one_or_none()
            )
        return self._turn_from_row(row) if row is not None else None

    async def list_turns(self, session_id: UUID) -> tuple[AgentTurn, ...]:
        async with self._session_factory() as db:
            rows = (
                (
                    await db.execute(
                        select(agent_turns)
                        .where(agent_turns.c.session_id == session_id)
                        .order_by(agent_turns.c.created_at, agent_turns.c.id)
                    )
                )
                .mappings()
                .all()
            )
        return tuple(self._turn_from_row(row) for row in rows)

    async def list_messages(self, session_id: UUID) -> tuple[Message, ...]:
        async with self._session_factory() as db:
            rows = (
                (
                    await db.execute(
                        select(agent_messages)
                        .where(agent_messages.c.session_id == session_id)
                        .order_by(agent_messages.c.event_sequence)
                    )
                )
                .mappings()
                .all()
            )
        return tuple(self._message_from_row(row) for row in rows)

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]:
        async with self._session_factory() as db:
            session_exists = await db.scalar(
                select(agent_sessions.c.id).where(agent_sessions.c.id == session_id)
            )
            if session_exists is None:
                raise SessionNotFound("session was not found")
            rows = (
                (
                    await db.execute(
                        select(agent_events)
                        .where(
                            agent_events.c.session_id == session_id,
                            agent_events.c.sequence > after_sequence,
                        )
                        .order_by(agent_events.c.sequence)
                        .limit(limit)
                    )
                )
                .mappings()
                .all()
            )
        return tuple(self._event_from_row(row) for row in rows)

    async def get_event(self, event_id: UUID) -> SessionEvent | None:
        async with self._session_factory() as db:
            row = (
                (
                    await db.execute(
                        select(agent_events).where(
                            agent_events.c.event_id == event_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
        return self._event_from_row(row) if row is not None else None

    def _session_values(self, session: AgentSession) -> dict[str, Any]:
        return {
            "id": session.id,
            "mode": session.mode.value,
            "title": session.title,
            "repository_ref": session.repository_ref,
            "base_commit": session.base_commit,
            "workspace_ref": (
                session.workspace_ref.model_dump(mode="json")
                if session.workspace_ref is not None
                else None
            ),
            "allowed_paths": list(session.allowed_paths),
            "test_command": list(session.test_command),
            "provider_profile": session.provider_profile,
            "status": session.status.value,
            "active_turn_id": session.active_turn_id,
            "session_context_artifact_id": session.session_context_artifact_id,
            "last_event_sequence": session.last_event_sequence,
            "version": session.version,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
        }

    def _turn_values(self, turn: AgentTurn) -> dict[str, Any]:
        return {
            "id": turn.id,
            "session_id": turn.session_id,
            "user_message_id": turn.user_message_id,
            "status": turn.status.value,
            "base_commit": turn.base_commit,
            "result_commit": turn.result_commit,
            "current_step": turn.current_step,
            "tool_call_count": turn.tool_call_count,
            "last_event_sequence": turn.last_event_sequence,
            "budget": turn.budget.model_dump(mode="json"),
            "budget_usage": turn.budget_usage.model_dump(mode="json"),
            "pending_approval": (
                turn.pending_approval.model_dump(mode="json")
                if turn.pending_approval is not None
                else None
            ),
            "outcome": (turn.outcome.model_dump(mode="json") if turn.outcome is not None else None),
            "failure_code": turn.failure_code,
            "version": turn.version,
            "created_at": turn.created_at,
            "updated_at": turn.updated_at,
            "completed_at": turn.completed_at,
        }

    @staticmethod
    def _message_values(message: Message) -> dict[str, Any]:
        return {
            "message_id": message.message_id,
            "session_id": message.session_id,
            "turn_id": message.turn_id,
            "role": message.role.value,
            "content": message.content,
            "event_sequence": message.event_sequence,
            "created_at": message.created_at,
        }

    @staticmethod
    def _event_values(event: SessionEvent) -> dict[str, Any]:
        return {
            "event_id": event.event_id,
            "session_id": event.session_id,
            "turn_id": event.turn_id,
            "step_id": event.step_id,
            "sequence": event.sequence,
            "type": event.type.value,
            "schema_version": event.schema_version,
            "created_at": event.created_at,
            "payload": event.payload,
            "causation_id": event.causation_id,
            "correlation_id": event.correlation_id,
        }

    @staticmethod
    def _session_from_row(row: Mapping[Any, Any]) -> AgentSession:
        return AgentSession.model_validate(
            {
                "id": row["id"],
                "mode": row["mode"],
                "title": row["title"],
                "repository_ref": row["repository_ref"],
                "base_commit": row["base_commit"],
                "workspace_ref": (
                    WorkspaceRef.model_validate(row["workspace_ref"])
                    if row["workspace_ref"] is not None
                    else None
                ),
                "allowed_paths": tuple(row["allowed_paths"]),
                "test_command": tuple(row["test_command"]),
                "provider_profile": row["provider_profile"],
                "status": row["status"],
                "active_turn_id": row["active_turn_id"],
                "session_context_artifact_id": row["session_context_artifact_id"],
                "last_event_sequence": row["last_event_sequence"],
                "version": row["version"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )

    @staticmethod
    def _turn_from_row(row: Mapping[Any, Any]) -> AgentTurn:
        return AgentTurn.model_validate(
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "user_message_id": row["user_message_id"],
                "status": row["status"],
                "base_commit": row["base_commit"],
                "result_commit": row["result_commit"],
                "current_step": row["current_step"],
                "tool_call_count": row["tool_call_count"],
                "last_event_sequence": row["last_event_sequence"],
                "budget": row["budget"],
                "budget_usage": row["budget_usage"],
                "pending_approval": row["pending_approval"],
                "outcome": row["outcome"],
                "failure_code": row["failure_code"],
                "version": row["version"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "completed_at": row["completed_at"],
            }
        )

    @staticmethod
    def _message_from_row(row: Mapping[Any, Any]) -> Message:
        values = {
            "message_id": row["message_id"],
            "session_id": row["session_id"],
            "turn_id": row["turn_id"],
            "content": row["content"],
            "event_sequence": row["event_sequence"],
            "created_at": row["created_at"],
        }
        if row["role"] == MessageRole.USER.value:
            return UserMessage.model_validate(values)
        return AssistantMessage.model_validate(values)

    @staticmethod
    def _event_from_row(row: Mapping[Any, Any]) -> SessionEvent:
        return SessionEvent(
            event_id=row["event_id"],
            session_id=row["session_id"],
            turn_id=row["turn_id"],
            step_id=row["step_id"],
            sequence=row["sequence"],
            type=EventType(row["type"]),
            schema_version=row["schema_version"],
            created_at=row["created_at"],
            payload=row["payload"],
            causation_id=row["causation_id"],
            correlation_id=row["correlation_id"],
        )
