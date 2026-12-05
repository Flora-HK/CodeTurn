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
    value = 900

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class BlockingProvider:
    name = "blocking"
    model = "blocking-model"

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.started.set()
        await self.release.wait()
        return ModelResponse(
            content=json.dumps(
                {
                    "type": "RESPOND",
                    "schema_version": "codeturn-v1",
                    "content": "This response must not win the cancellation race.",
                }
            ),
            input_tokens=1,
            output_tokens=1,
        )


def test_running_turn_cancels_immediately_while_model_is_waiting() -> None:
    async def scenario() -> None:
        provider = BlockingProvider()
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Cancellation",
            idempotency_key="create-cancel-running-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Wait before answering",
            expected_session_version=session.version,
            idempotency_key="send-cancel-running-0001",
        )
        await asyncio.wait_for(provider.started.wait(), timeout=2)
        running = await service.get_turn(sent.turn.id)
        assert running.status is TurnStatus.RUNNING

        requested = await service.cancel_turn(
            session.id,
            running.id,
            expected_turn_version=running.version,
            reason="operator stopped",
            idempotency_key="cancel-running-turn-0001",
        )
        assert requested.status is TurnStatus.RUNNING
        await asyncio.wait_for(service.wait_for_idle(), timeout=1.5)

        cancelled = await service.get_turn(running.id)
        events = await service.list_events(session.id)
        assert cancelled.status is TurnStatus.CANCELLED
        assert not provider.release.is_set()
        assert events[-1].type.value == "TURN_CANCELLED"
        assert not any(event.type.value == "ASSISTANT_MESSAGE_RECORDED" for event in events)

    asyncio.run(scenario())
