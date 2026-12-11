from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.event import SessionEvent
from codeturn.domain.message import Message
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn


@runtime_checkable
class SessionRepository(Protocol):
    async def create_session(
        self,
        session: AgentSession,
        event: SessionEvent,
    ) -> None: ...

    async def create_started_session(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
        turn: AgentTurn,
        user_message: Message,
    ) -> None: ...

    async def get_session(self, session_id: UUID) -> AgentSession | None: ...

    async def list_sessions(self) -> tuple[AgentSession, ...]: ...

    async def enqueue_turn(
        self,
        session: AgentSession,
        turn: AgentTurn,
        user_message: Message,
        events: tuple[SessionEvent, ...],
        *,
        expected_version: int,
    ) -> None: ...

    async def apply_event(
        self,
        event: SessionEvent,
        *,
        expected_sequence: int,
        session: AgentSession,
        turn: AgentTurn | None = None,
        message: Message | None = None,
    ) -> None: ...

    async def get_turn(self, turn_id: UUID) -> AgentTurn | None: ...

    async def list_turns(self, session_id: UUID) -> tuple[AgentTurn, ...]: ...

    async def list_messages(self, session_id: UUID) -> tuple[Message, ...]: ...

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]: ...

    async def get_event(self, event_id: UUID) -> SessionEvent | None: ...
