import asyncio
from datetime import UTC, datetime
from uuid import UUID

from codeturn.adapters.model.resilient import ReliableModelProvider, RetryPolicy
from codeturn.adapters.model.summary import DeterministicContextSummarizer
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.model import (
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    TextBlock,
)
from codeturn.evaluation.runtime import MemoryArtifactStore
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError
from codeturn.runtime.session_compactor import SessionContextCompactor

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += __import__("datetime").timedelta(microseconds=1)
        return self.value


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class TransientProvider:
    name = "transient"
    model = "transient-v1"

    def __init__(self) -> None:
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        if self.calls == 1:
            raise ModelProviderError(ModelFailureKind.SERVER_ERROR)
        return ModelResponse(
            content=(
                '{"type":"RESPOND","schema_version":"codeturn-v1",'
                '"content":"Recovered after retry."}'
            ),
            input_tokens=9,
            output_tokens=4,
        )


class RejectedProvider:
    name = "rejected"
    model = "rejected-v1"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        raise ModelProviderError(
            ModelFailureKind.CLIENT_ERROR,
            status_code=400,
        )


class OverflowProvider:
    name = "overflow"
    model = "overflow-v1"
    capabilities = ProviderCapabilities()

    def __init__(self, outcomes: tuple[str, ...]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if outcome == "overflow":
            raise ModelProviderError(ModelFailureKind.CONTEXT_OVERFLOW)
        return ModelResponse(
            blocks=(TextBlock(text="done"),),
            input_tokens=1,
            output_tokens=1,
        )


async def run_overflow_turn(provider: OverflowProvider):
    repository = InMemorySessionRepository()
    artifacts = MemoryArtifactStore()
    service = SessionService(
        repository=repository,
        provider=provider,
        clock=Clock(),
        id_factory=ids(),
        artifact_store=artifacts,
        context_compactor=SessionContextCompactor(
            artifacts=artifacts,
            summarizer=DeterministicContextSummarizer(),
            clock=Clock(),
            id_factory=ids(),
        ),
        run_scheduled_turns=True,
    )
    session = await service.create_session(
        mode="CHAT",
        title="Overflow",
        idempotency_key="create-overflow-chat-0001",
    )
    sent = await service.send_message(
        session.id,
        content="Continue after context overflow",
        expected_session_version=session.version,
        idempotency_key="send-overflow-chat-0001",
    )
    await service.wait_for_idle()
    return (
        await repository.get_turn(sent.turn.id),
        await repository.list_events(session.id),
    )


async def run_two_message_turn(provider: OverflowProvider):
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
        title="Candidate metrics",
        idempotency_key="create-candidate-chat-0001",
    )
    first = await service.send_message(
        session.id,
        content="First message",
        expected_session_version=session.version,
        idempotency_key="send-candidate-chat-0001",
    )
    await service.wait_for_idle()
    current = await repository.get_session(session.id)
    assert current is not None
    await service.send_message(
        session.id,
        content="Second message",
        expected_session_version=current.version,
        idempotency_key="send-candidate-chat-0002",
    )
    await service.wait_for_idle()
    return await repository.get_turn(first.turn.id), await repository.list_events(session.id)


def test_runtime_model_request_records_candidate_counts() -> None:
    _, events = asyncio.run(run_two_message_turn(OverflowProvider(("success", "success"))))

    requested = [
        event for event in events if event.type.value == "MODEL_REQUESTED"
    ]
    assert len(requested) == 2
    manifest = requested[-1].payload["context_manifest"]
    assert manifest["selected_candidate_count"] > 0
    assert manifest["omitted_candidate_count"] >= 0


def test_turn_completes_after_retryable_provider_failure() -> None:
    async def scenario() -> None:
        primary = TransientProvider()
        reliable = ReliableModelProvider(
            primary,
            policy=RetryPolicy(
                max_attempts=2,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            sleep=_no_sleep,
        )
        repository = InMemorySessionRepository()
        service = SessionService(
            repository=repository,
            provider=reliable,
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=True,
        )

        session = await service.create_session(
            mode="CHAT",
            title="Retry",
            idempotency_key="create-retry-chat-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Recover from a transient provider failure",
            expected_session_version=session.version,
            idempotency_key="send-retry-chat-0001",
        )
        await service.wait_for_idle()

        turn = await repository.get_turn(sent.turn.id)
        messages = await repository.list_messages(session.id)
        events = await repository.list_events(session.id)

        assert turn is not None
        assert turn.status.value == "COMPLETED"
        assert messages[-1].content == "Recovered after retry."
        assert sum(event.type.value == "MODEL_REQUESTED" for event in events) == 1
        assert primary.calls == 2
        metrics = reliable.metrics.snapshot()
        assert metrics.requests == 1
        assert metrics.provider_attempts == 2
        assert metrics.retries == 1
        assert metrics.failures_by_kind[ModelFailureKind.SERVER_ERROR] == 1

    asyncio.run(scenario())


def test_context_overflow_rebuilds_once_then_succeeds() -> None:
    provider = OverflowProvider(("overflow", "success"))

    turn, events = asyncio.run(run_overflow_turn(provider))

    assert turn is not None
    assert turn.status.value == "COMPLETED"
    requested = [
        event for event in events if event.type.value == "MODEL_REQUESTED"
    ]
    assert [event.payload["request_generation"] for event in requested] == [1, 2]
    assert requested[1].payload["request_reason"] == "REACTIVE_REBUILD"
    assert provider.calls == 2


def test_second_context_overflow_fails_without_loop() -> None:
    provider = OverflowProvider(("overflow", "overflow"))

    turn, events = asyncio.run(run_overflow_turn(provider))

    assert turn is not None
    assert provider.calls == 2
    assert turn.failure_code == "BUDGET_EXHAUSTED"
    assert any(event.type.value == "TURN_FAILED" for event in events)


def test_failed_turn_persists_provider_failure_kind_and_status() -> None:
    async def scenario() -> None:
        repository = InMemorySessionRepository()
        service = SessionService(
            repository=repository,
            provider=RejectedProvider(),
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Rejected",
            idempotency_key="create-rejected-chat-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Fail with a typed provider error",
            expected_session_version=session.version,
            idempotency_key="send-rejected-chat-0001",
        )
        await service.wait_for_idle()

        turn = await repository.get_turn(sent.turn.id)
        events = await repository.list_events(session.id)
        failure = next(
            event for event in events if event.type.value == "TURN_FAILED"
        )

        assert turn is not None
        assert turn.failure_code == "MODEL_ERROR"
        assert failure.payload["failure_kind"] == "client_error"
        assert failure.payload["status_code"] == 400

    asyncio.run(scenario())


async def _no_sleep(delay: float) -> None:
    _ = delay
