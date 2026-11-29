import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import TurnStatus
from codeturn.domain.model import ModelRequest, ModelResponse

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 1000

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class QueuedProvider:
    name = "queue"
    model = "queue-model"

    def __init__(self) -> None:
        self.calls = 0
        self.first_started = asyncio.Event()
        self.release_first = asyncio.Event()

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        if self.calls == 1:
            self.first_started.set()
            await self.release_first.wait()
        return ModelResponse(
            content=json.dumps(
                {
                    "type": "RESPOND",
                    "schema_version": "codeturn-v1",
                    "content": f"answer {self.calls}",
                }
            ),
            input_tokens=1,
            output_tokens=1,
        )


def test_one_active_turn_and_fifo_queue_order() -> None:
    async def scenario() -> None:
        provider = QueuedProvider()
        repository = InMemorySessionRepository()
        service = SessionService(
            repository=repository,
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Queued turns",
            idempotency_key="create-queued-session-0001",
        )
        first = await service.send_message(
            session.id,
            content="first",
            expected_session_version=session.version,
            idempotency_key="send-queued-message-0001",
        )
        await asyncio.wait_for(provider.first_started.wait(), timeout=2)
        current = await service.get_session(session.id)
        second = await service.send_message(
            session.id,
            content="second",
            expected_session_version=current.version,
            idempotency_key="send-queued-message-0002",
        )

        running = await service.get_turn(first.turn.id)
        queued = await service.get_turn(second.turn.id)
        assert running.status is TurnStatus.RUNNING
        assert queued.status is TurnStatus.QUEUED

        provider.release_first.set()
        await service.wait_for_idle()
        turns = await service.list_turns(session.id)
        messages = await service.list_messages(session.id)

        assert [turn.status for turn in turns] == [
            TurnStatus.COMPLETED,
            TurnStatus.COMPLETED,
        ]
        assert [message.content for message in messages] == [
            "first",
            "second",
            "answer 1",
            "answer 2",
        ]

    asyncio.run(scenario())
