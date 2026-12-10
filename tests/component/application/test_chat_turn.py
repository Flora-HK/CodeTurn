import asyncio
from datetime import UTC, datetime
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.model import ModelResponse, TextBlock, ToolCallBlock

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self):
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


def test_chat_turn_calls_mock_provider_and_persists_messages() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=(
                        '{"type":"RESPOND","schema_version":"codeturn-v1",'
                        '"content":"Protocols describe structural behavior."}'
                    ),
                    input_tokens=12,
                    output_tokens=8,
                ),
            )
        )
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
            title="Protocols",
            idempotency_key="create-chat-session-0001",
        )
        result = await service.send_message(
            session.id,
            content="Explain protocols",
            expected_session_version=session.version,
            idempotency_key="send-chat-message-0001",
        )
        await service.wait_for_idle()

        stored = await repository.get_session(session.id)
        messages = await repository.list_messages(session.id)
        events = await repository.list_events(session.id)
        turn = await repository.get_turn(result.turn.id)

        assert stored is not None
        assert turn is not None
        assert turn.status.value == "COMPLETED"
        assert stored.active_turn_id is None
        assert [message.role.value for message in messages] == ["USER", "ASSISTANT"]
        assert messages[-1].content == "Protocols describe structural behavior."
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))
        assert events[-1].type.value == "TURN_COMPLETED"
        assert len(provider.requests) == 1

    asyncio.run(scenario())


def test_model_request_records_context_manifest_without_prompt_body() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    blocks=(TextBlock(text="Current request received."),),
                    input_tokens=12,
                    output_tokens=8,
                ),
            )
        )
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
            title="Manifest",
            idempotency_key="create-context-manifest-0001",
        )
        await service.send_message(
            session.id,
            content="Explain this current request",
            expected_session_version=session.version,
            idempotency_key="send-context-manifest-0001",
        )
        await service.wait_for_idle()

        events = await repository.list_events(session.id)
        requested = next(event for event in events if event.type.value == "MODEL_REQUESTED")
        manifest = requested.payload["context_manifest"]

        assert manifest["schema_version"] == "context-ledger-v2"
        assert manifest["selected_evidence_count"] == 0
        assert manifest["usable_context_tokens"] > 0
        assert manifest["estimated_request_tokens"] > 0
        assert len(manifest["manifest_hash"]) == 64
        assert "Explain this current request" not in str(requested.payload)
        assert provider.requests[-1].messages[-1].content == "Explain this current request"

    asyncio.run(scenario())


def test_chat_tool_call_is_returned_to_model_as_denied_observation() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    blocks=(
                        ToolCallBlock(
                            provider_call_id="call-chat",
                            tool_name="list_files",
                            arguments={"path": "."},
                        ),
                    ),
                    input_tokens=4,
                    output_tokens=2,
                ),
                ModelResponse(
                    blocks=(TextBlock(text="Chat sessions do not expose repository tools."),),
                    input_tokens=6,
                    output_tokens=4,
                ),
            )
        )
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
            title="Denied tool",
            idempotency_key="create-chat-tool-denied-0001",
        )
        await service.send_message(
            session.id,
            content="Try a repository tool",
            expected_session_version=session.version,
            idempotency_key="send-chat-tool-denied-0001",
        )
        await service.wait_for_idle()

        events = await repository.list_events(session.id)
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 0
        observation = next(
            event for event in events if event.type.value == "OBSERVATION_RECORDED"
        )
        assert observation.payload["observation"]["status"] == "DENIED"
        second_request = provider.requests[-1]
        tool_result = next(
            message for message in second_request.messages if message.role.value == "tool"
        )
        assert tool_result.tool_call_id == "call-chat"
        assert "DENIED" in (tool_result.content or "")

    asyncio.run(scenario())
