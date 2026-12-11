import asyncio
from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ProviderCapabilities
from codeturn.domain.session import create_chat_session
from codeturn.runtime.context_assembler import ContextAssembler
from codeturn.runtime.event_reader import list_all_events

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
SESSION_ID = UUID(int=81_001)
TURN_ID = UUID(int=81_002)


class LargeRepository:
    def __init__(self, events: tuple[SessionEvent, ...]) -> None:
        self.events = events

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]:
        assert session_id == SESSION_ID
        return tuple(
            event
            for event in self.events
            if event.sequence > after_sequence
        )[:limit]


def large_events() -> tuple[SessionEvent, ...]:
    values = [
        SessionEvent(
            event_id=UUID(int=90_000 + sequence),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=sequence,
            type=EventType.MODEL_REQUESTED,
            created_at=NOW,
            payload={"step_index": sequence},
        )
        for sequence in range(1, 4_999)
    ]
    values.extend(
        (
            SessionEvent(
                event_id=UUID(int=90_000 + 4_999),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                sequence=4_999,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=NOW,
                payload={"content": "Find the latest parser state."},
            ),
            SessionEvent(
                event_id=UUID(int=90_000 + 5_000),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                sequence=5_000,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=NOW,
                payload={"content": "Current step: answer from the newest evidence."},
            ),
        )
    )
    return tuple(values)


def test_5000_event_assembly_sees_current_step_without_splitting_view() -> None:
    async def scenario() -> None:
        session = create_chat_session(
            session_id=SESSION_ID,
            title="5k events",
            created_at=NOW,
        )
        events = await list_all_events(
            LargeRepository(large_events()),  # pyright: ignore[reportArgumentType]
            SESSION_ID,
            batch_size=500,
        )

        assembly = ContextAssembler().build(
            session,
            events,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
        )

        assert events[-1].sequence == 5_000
        assert assembly.manifest.source_event_range == (1, 5_000)
        assert assembly.manifest.selected_candidates
        assert all(
            item.sequence <= assembly.manifest.source_event_range[1]
            for item in assembly.manifest.selected_candidates
        )
        assert assembly.request.messages[-1].content == (
            "Current step: answer from the newest evidence."
        )
        assert assembly.manifest.current_request_preserved
        assert assembly.manifest.tool_pairs_preserved

    asyncio.run(scenario())
