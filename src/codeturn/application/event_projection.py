import asyncio
from uuid import UUID

from codeturn.domain.errors import SessionNotFound, TurnNotFound, VersionConflict
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import Message
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn


class InMemorySessionRepository:
    """Deterministic repository used by unit and component tests."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, AgentSession] = {}
        self._turns: dict[UUID, AgentTurn] = {}
        self._messages: dict[UUID, Message] = {}
        self._events: dict[UUID, list[SessionEvent]] = {}
        self._lock = asyncio.Lock()

    async def create_session(
        self,
        session: AgentSession,
        event: SessionEvent,
    ) -> None:
        async with self._lock:
            if session.id in self._sessions:
                raise VersionConflict("session already exists")
            if event.session_id != session.id or event.sequence != 1:
                raise VersionConflict("initial event sequence must be one")
            self._sessions[session.id] = session
            self._events[session.id] = [event]

    async def create_started_session(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
        turn: AgentTurn,
        user_message: Message,
    ) -> None:
        async with self._lock:
            if session.id in self._sessions:
                raise VersionConflict("session already exists")
            if user_message.session_id != session.id or turn.session_id != session.id:
                raise VersionConflict("message and turn must belong to the session")
            if user_message.turn_id != turn.id:
                raise VersionConflict("user message must belong to the first turn")
            self._validate_event_chain(session.id, events, 0)
            if not events or events[-1].sequence != session.last_event_sequence:
                raise VersionConflict("event sequence does not match session projection")
            self._sessions[session.id] = session
            self._turns[turn.id] = turn
            self._messages[user_message.message_id] = user_message
            self._events[session.id] = list(events)

    async def get_session(self, session_id: UUID) -> AgentSession | None:
        async with self._lock:
            return self._sessions.get(session_id)

    async def list_sessions(self) -> tuple[AgentSession, ...]:
        async with self._lock:
            return tuple(
                sorted(
                    self._sessions.values(),
                    key=lambda item: (item.updated_at, str(item.id)),
                    reverse=True,
                )
            )

    async def enqueue_turn(
        self,
        session: AgentSession,
        turn: AgentTurn,
        user_message: Message,
        events: tuple[SessionEvent, ...],
        *,
        expected_version: int,
    ) -> None:
        async with self._lock:
            current = self._sessions.get(session.id)
            if current is None:
                raise SessionNotFound("session was not found")
            if current.version != expected_version:
                raise VersionConflict("session version conflict")
            if not events or events[-1].sequence != session.last_event_sequence:
                raise VersionConflict("event sequence does not match session projection")
            if user_message.session_id != session.id or turn.session_id != session.id:
                raise VersionConflict("message and turn must belong to the session")
            self._validate_event_chain(session.id, events, current.last_event_sequence)
            self._sessions[session.id] = session
            self._turns[turn.id] = turn
            self._messages[user_message.message_id] = user_message
            self._events[session.id].extend(events)

    async def apply_event(
        self,
        event: SessionEvent,
        *,
        expected_sequence: int,
        session: AgentSession,
        turn: AgentTurn | None = None,
        message: Message | None = None,
    ) -> None:
        async with self._lock:
            current = self._sessions.get(event.session_id)
            if current is None:
                raise SessionNotFound("session was not found")
            if current.last_event_sequence != expected_sequence:
                raise VersionConflict("session event sequence conflict")
            if event.sequence != expected_sequence + 1:
                raise VersionConflict("next event sequence is invalid")
            if session.id != event.session_id or session.last_event_sequence != event.sequence:
                raise VersionConflict("session projection sequence is invalid")
            if turn is not None and turn.id != event.turn_id:
                raise VersionConflict("turn projection does not match event")
            if message is not None and (
                message.session_id != event.session_id
                or message.turn_id != event.turn_id
                or message.event_sequence != event.sequence
            ):
                raise VersionConflict("message projection does not match event")
            self._sessions[session.id] = session
            if turn is not None:
                self._turns[turn.id] = turn
            if message is not None:
                self._messages[message.message_id] = message
            self._events[session.id].append(event)

    async def get_turn(self, turn_id: UUID) -> AgentTurn | None:
        async with self._lock:
            return self._turns.get(turn_id)

    async def list_turns(self, session_id: UUID) -> tuple[AgentTurn, ...]:
        async with self._lock:
            return tuple(
                sorted(
                    (turn for turn in self._turns.values() if turn.session_id == session_id),
                    key=lambda item: (item.created_at, str(item.id)),
                )
            )

    async def list_messages(self, session_id: UUID) -> tuple[Message, ...]:
        async with self._lock:
            return tuple(
                sorted(
                    (
                        message
                        for message in self._messages.values()
                        if message.session_id == session_id
                    ),
                    key=lambda item: item.event_sequence,
                )
            )

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]:
        async with self._lock:
            if session_id not in self._sessions:
                raise SessionNotFound("session was not found")
            return tuple(
                event for event in self._events[session_id] if event.sequence > after_sequence
            )[:limit]

    async def get_event(self, event_id: UUID) -> SessionEvent | None:
        async with self._lock:
            return next(
                (
                    event
                    for events in self._events.values()
                    for event in events
                    if event.event_id == event_id
                ),
                None,
            )

    def _validate_event_chain(
        self,
        session_id: UUID,
        events: tuple[SessionEvent, ...],
        current_sequence: int,
    ) -> None:
        expected = current_sequence + 1
        for event in events:
            if event.session_id != session_id or event.sequence != expected:
                raise VersionConflict("event batch sequence is invalid")
            expected += 1

    async def require_turn(self, turn_id: UUID) -> AgentTurn:
        turn = await self.get_turn(turn_id)
        if turn is None:
            raise TurnNotFound("turn was not found")
        return turn
