import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.api.projections import event_response
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.enums import ArtifactKind, EventType, TurnStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ModelRequest, ModelResponse
from codeturn.domain.turn import transition_turn

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids(start: int = 100):
    value = start

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class MemoryArtifactStore:
    def __init__(self, *, fail_put: bool = False) -> None:
        self.items: list[tuple[ArtifactRef, bytes]] = []
        self._ids = ids(1000)
        self._clock = Clock()
        self._fail_put = fail_put

    async def put(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ):
        if self._fail_put:
            raise OSError("artifact write failed")
        artifact = ArtifactRef(
            artifact_id=self._ids(),
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=f"{len(self.items)}.bin",
            created_at=self._clock(),
        )
        self.items.append((artifact, content))
        return artifact

    async def get(self, artifact: ArtifactRef) -> bytes:
        return next(content for ref, content in self.items if ref == artifact)

    async def list(self, session_id: UUID) -> tuple[ArtifactRef, ...]:
        return tuple(ref for ref, _ in self.items if ref.session_id == session_id)


class MemoryCheckpointStore:
    def __init__(self) -> None:
        self.items: dict[UUID, list[TurnCheckpoint]] = {}

    async def save(self, checkpoint: TurnCheckpoint) -> None:
        self.items.setdefault(checkpoint.turn_id, []).append(checkpoint)

    async def latest(self, turn_id: UUID) -> TurnCheckpoint | None:
        values = self.items.get(turn_id, [])
        return values[-1] if values else None


class NeverProvider:
    name = "never"
    model = "never"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        raise AssertionError("recovery must replay the persisted model output")


def test_model_response_content_is_persisted_as_referenced_artifact() -> None:
    async def scenario() -> None:
        raw = json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": "durable answer",
            },
            separators=(",", ":"),
        )
        artifacts = MemoryArtifactStore()
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=ScriptedModelProvider(
                (
                    ModelResponse(
                        content=raw,
                        input_tokens=3,
                        output_tokens=2,
                    ),
                )
            ),
            clock=Clock(),
            id_factory=ids(),
            artifact_store=artifacts,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Artifact",
            idempotency_key="create-model-output-artifact-0001",
        )
        await service.send_message(
            session.id,
            content="answer",
            expected_session_version=session.version,
            idempotency_key="send-model-output-artifact-0001",
        )
        await service.wait_for_idle()

        stored = [
            (artifact, content)
            for artifact, content in artifacts.items
            if artifact.kind is ArtifactKind.MODEL_OUTPUT
        ]
        assert len(stored) == 1
        artifact, content = stored[0]
        payload = json.loads(content)
        assert payload["blocks"] == [{"type": "text", "text": "durable answer"}]
        assert payload["content"] == "durable answer"
        assert artifact.sha256 == hashlib.sha256(content).hexdigest()

        events = await service.list_events(session.id)
        response = next(
            event for event in events if event.type.value == "MODEL_RESPONDED"
        )
        assert response.payload["model_output_artifact_id"] == str(artifact.artifact_id)
        assert response.payload["model_output_sha256"] == artifact.sha256
        assert "content" not in event_response(response).payload

    asyncio.run(scenario())


def test_model_output_artifact_write_failure_fails_turn() -> None:
    async def scenario() -> None:
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=ScriptedModelProvider(
                (
                    ModelResponse(
                        content=(
                            '{"type":"RESPOND","schema_version":"codeturn-v1",'
                            '"content":"must not be accepted"}'
                        ),
                        input_tokens=1,
                        output_tokens=1,
                    ),
                )
            ),
            clock=Clock(),
            id_factory=ids(),
            artifact_store=MemoryArtifactStore(fail_put=True),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Artifact failure",
            idempotency_key="create-model-output-failure-0001",
        )
        sent = await service.send_message(
            session.id,
            content="answer",
            expected_session_version=session.version,
            idempotency_key="send-model-output-failure-0001",
        )
        await service.wait_for_idle()

        turn = await service.get_turn(sent.turn.id)
        messages = await service.list_messages(session.id)
        assert turn.status is TurnStatus.FAILED
        assert turn.failure_code == "CHECKPOINT_INVALID"
        assert messages[-1].role.value == "USER"

    asyncio.run(scenario())


@pytest.mark.parametrize("corrupt_artifact", (False, True))
def test_recovery_replays_model_output_without_calling_provider(
    corrupt_artifact: bool,
) -> None:
    async def scenario() -> None:
        raw = json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": "replayed answer",
            },
            separators=(",", ":"),
        )
        repository = InMemorySessionRepository()
        artifacts = MemoryArtifactStore()
        checkpoints = MemoryCheckpointStore()
        clock = Clock()
        first = SessionService(
            repository=repository,
            provider=ScriptedModelProvider(()),
            clock=clock,
            id_factory=ids(100),
            artifact_store=artifacts,
            checkpoint_store=checkpoints,
        )
        session = await first.create_session(
            mode="CHAT",
            title="Replay",
            idempotency_key="create-model-output-replay-0001",
        )
        sent = await first.send_message(
            session.id,
            content="recover",
            expected_session_version=session.version,
            idempotency_key="send-model-output-replay-0001",
        )

        queued = await repository.get_turn(sent.turn.id)
        assert queued is not None
        running = transition_turn(
            queued,
            TurnStatus.RUNNING,
            at=clock(),
            expected_version=queued.version,
        )
        current_session = await repository.get_session(session.id)
        assert current_session is not None
        started_sequence = current_session.last_event_sequence + 1
        running = running.model_copy(update={"last_event_sequence": started_sequence})
        started_session = current_session.model_copy(
            update={
                "active_turn_id": running.id,
                "last_event_sequence": started_sequence,
                "updated_at": clock(),
            }
        )
        await repository.apply_event(
            SessionEvent(
                event_id=ids(300)(),
                session_id=session.id,
                turn_id=running.id,
                sequence=started_sequence,
                type=EventType.TURN_STARTED,
                created_at=clock(),
            ),
            expected_sequence=current_session.last_event_sequence,
            session=started_session,
            turn=running,
        )

        checkpoint = TurnCheckpoint(
            checkpoint_id=ids(400)(),
            session_id=session.id,
            turn_id=running.id,
            version=running.last_event_sequence,
            last_event_sequence=running.last_event_sequence,
            next_step=0,
            created_at=clock(),
        )
        await checkpoints.save(checkpoint)
        checkpoint_session = await repository.get_session(session.id)
        assert checkpoint_session is not None
        checkpoint_sequence = checkpoint_session.last_event_sequence + 1
        running = running.model_copy(update={"last_event_sequence": checkpoint_sequence})
        await repository.apply_event(
            SessionEvent(
                event_id=ids(500)(),
                session_id=session.id,
                turn_id=running.id,
                sequence=checkpoint_sequence,
                type=EventType.CHECKPOINT_SAVED,
                created_at=clock(),
                payload={"checkpoint_id": str(checkpoint.checkpoint_id)},
            ),
            expected_sequence=checkpoint_session.last_event_sequence,
            session=checkpoint_session.model_copy(
                update={
                    "last_event_sequence": checkpoint_sequence,
                    "updated_at": clock(),
                }
            ),
            turn=running,
        )

        artifact = await artifacts.put(
            session_id=session.id,
            turn_id=running.id,
            kind=ArtifactKind.MODEL_OUTPUT,
            media_type="application/json",
            content=raw.encode("utf-8"),
        )
        if corrupt_artifact:
            artifacts.items[-1] = (artifact, b"corrupted")
        step_id = UUID(int=600)
        request_session = await repository.get_session(session.id)
        assert request_session is not None
        request_sequence = request_session.last_event_sequence + 1
        running = running.model_copy(update={"last_event_sequence": request_sequence})
        await repository.apply_event(
            SessionEvent(
                event_id=ids(700)(),
                session_id=session.id,
                turn_id=running.id,
                step_id=step_id,
                sequence=request_sequence,
                type=EventType.MODEL_REQUESTED,
                created_at=clock(),
                payload={"step_index": 1},
            ),
            expected_sequence=request_session.last_event_sequence,
            session=request_session.model_copy(
                update={
                    "last_event_sequence": request_sequence,
                    "updated_at": clock(),
                }
            ),
            turn=running,
        )

        response_session = await repository.get_session(session.id)
        assert response_session is not None
        response_sequence = response_session.last_event_sequence + 1
        running = running.model_copy(
            update={
                "current_step": 1,
                "last_event_sequence": response_sequence,
                "budget_usage": running.budget_usage.record_model(
                    input_tokens=1,
                    output_tokens=1,
                    cost=Decimal("0"),
                ),
                "updated_at": clock(),
            }
        )
        await repository.apply_event(
            SessionEvent(
                event_id=ids(800)(),
                session_id=session.id,
                turn_id=running.id,
                step_id=step_id,
                sequence=response_sequence,
                type=EventType.MODEL_RESPONDED,
                created_at=clock(),
                payload={
                    "step_index": 1,
                    "input_tokens": 1,
                    "output_tokens": 1,
                    "cost_usd": "0",
                    "model_output_artifact_id": str(artifact.artifact_id),
                    "model_output_sha256": artifact.sha256,
                },
            ),
            expected_sequence=response_session.last_event_sequence,
            session=response_session.model_copy(
                update={
                    "last_event_sequence": response_sequence,
                    "updated_at": clock(),
                }
            ),
            turn=running,
        )

        recovered = SessionService(
            repository=repository,
            provider=NeverProvider(),
            clock=clock,
            id_factory=ids(900),
            artifact_store=artifacts,
            checkpoint_store=checkpoints,
            run_scheduled_turns=True,
        )
        await recovered.recover()
        await recovered.wait_for_idle()

        completed = await repository.get_turn(sent.turn.id)
        messages = await repository.list_messages(session.id)
        events = await repository.list_events(session.id)
        assert completed is not None
        if corrupt_artifact:
            assert completed.status is TurnStatus.FAILED
            assert completed.failure_code == "CHECKPOINT_INVALID"
        else:
            assert completed.status is TurnStatus.COMPLETED
            assert messages[-1].content == "replayed answer"
        assert sum(event.type is EventType.MODEL_REQUESTED for event in events) == 1
        resumed = next(event for event in events if event.type is EventType.TURN_RESUMED)
        assert resumed.payload["resume_action"] == "REPLAY_MODEL_OUTPUT"

    asyncio.run(scenario())
