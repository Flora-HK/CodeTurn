import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import TurnStatus
from codeturn.domain.model import ModelResponse

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_postgres_session_event_and_message_round_trip(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        repository = PostgresSessionRepository(session_factory)
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=(
                        '{"type":"RESPOND","schema_version":"codeturn-v1",'
                        '"content":"Session facts survive PostgreSQL."}'
                    ),
                    input_tokens=7,
                    output_tokens=5,
                ),
            )
        )
        service = SessionService(
            repository=repository,
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=True,
        )
        created = await service.create_session(
            mode="CHAT",
            title="Persistence",
            idempotency_key="create-session-postgres-0001",
        )
        sent = await service.send_message(
            created.id,
            content="Persist this turn",
            expected_session_version=created.version,
            idempotency_key="send-message-postgres-0001",
        )
        await service.wait_for_idle()

        stored = await repository.get_session(created.id)
        turn = await repository.get_turn(sent.turn.id)
        messages = await repository.list_messages(created.id)
        events = await repository.list_events(created.id)

        assert stored is not None
        assert turn is not None
        assert turn.status is TurnStatus.COMPLETED
        assert [message.role.value for message in messages] == ["USER", "ASSISTANT"]
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))
        assert events[-1].type.value == "TURN_COMPLETED"

    asyncio.run(scenario())
