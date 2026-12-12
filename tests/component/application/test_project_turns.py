import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.errors import VersionConflict
from codeturn.domain.model import ModelResponse
from codeturn.domain.workspace import WorkspaceRef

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


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.created = 0
        self.attached = 0
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=70_001),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def create(self, spec):
        _ = spec
        self.created += 1
        return self.ref

    async def attach(self, workspace: WorkspaceRef):
        self.attached += 1
        return workspace

    async def destroy(self, workspace: WorkspaceRef) -> None:
        _ = workspace

    async def commit(self, workspace: WorkspaceRef) -> str:
        self.ref = workspace.model_copy(
            update={"head_commit": "b" * 40, "generation": 1}
        )
        return "b" * 40


class FailingAttachWorkspaceRuntime(FakeWorkspaceRuntime):
    async def attach(self, workspace: WorkspaceRef):
        _ = workspace
        raise VersionConflict("project workspace is unavailable")


def response(content: str) -> ModelResponse:
    return ModelResponse(
        content=(
            '{"type":"RESPOND","schema_version":"codeturn-v1",'
            f'"content":{__import__("json").dumps(content)}}}'
        ),
        input_tokens=2,
        output_tokens=1,
    )


def test_second_turn_reuses_same_workspace(tmp_path: Path) -> None:
    async def scenario() -> None:
        workspace_runtime = FakeWorkspaceRuntime()
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=ScriptedModelProvider((response("first"), response("second"))),
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Repository analysis",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            allowed_paths=(),
            idempotency_key="create-project-session-0001",
        )
        first = await service.send_message(
            session.id,
            content="Inspect the repository",
            expected_session_version=session.version,
            idempotency_key="send-project-message-0001",
        )
        await service.wait_for_idle()
        current = await service.get_session(session.id)
        assert (
            current.workspace_ref.model_dump().get("head_commit") == "b" * 40
        )
        second = await service.send_message(
            session.id,
            content="Explain the module",
            expected_session_version=current.version,
            idempotency_key="send-project-message-0002",
        )
        await service.wait_for_idle()

        assert workspace_runtime.created == 1
        assert workspace_runtime.attached >= 2
        assert first.turn.session_id == second.turn.session_id == session.id
        assert (await service.get_session(session.id)).workspace_ref == workspace_runtime.ref

    asyncio.run(scenario())


def test_workspace_attach_failure_is_terminal_not_queued() -> None:
    async def scenario() -> None:
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=ScriptedModelProvider((response("unreachable"),)),
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=FailingAttachWorkspaceRuntime(),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Broken workspace",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-broken-workspace-0001",
        )
        sent = await service.send_message(
            session.id,
            content="This should fail closed",
            expected_session_version=session.version,
            idempotency_key="send-broken-workspace-0001",
        )
        await service.wait_for_idle()

        turn = await service.get_turn(sent.turn.id)
        events = await service.list_events(session.id)

        assert turn.status.value == "FAILED"
        assert turn.failure_code == "WORKSPACE_UNAVAILABLE"
        assert any(
            event.type.value == "TURN_FAILED"
            and event.payload.get("error_code") == "WORKSPACE_UNAVAILABLE"
            for event in events
        )

    asyncio.run(scenario())
