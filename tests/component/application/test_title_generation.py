import asyncio
from datetime import UTC, datetime
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import EventType, WorkspaceState
from codeturn.domain.model import ModelResponse
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=90_001),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def create(self, spec):
        _ = spec
        return self.ref

    async def destroy(self, workspace):
        _ = workspace


class BlockingTitleProvider:
    name = "blocking-title"
    model = "blocking-title"

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.title = "自动名称"

    async def decide(self, request):
        _ = request
        self.started.set()
        await self.release.wait()
        return ModelResponse(
            content=f'{{"title":"{self.title}"}}',
            input_tokens=1,
            output_tokens=1,
        )


class FailingTitleProvider:
    name = "failing-title"
    model = "failing-title"

    async def decide(self, request):
        _ = request
        raise RuntimeError("title provider unavailable")


def make_service(
    *,
    title_provider,
    run_scheduled_turns: bool = False,
) -> tuple[SessionService, InMemorySessionRepository]:
    repository = InMemorySessionRepository()
    service = SessionService(
        repository=repository,
        provider=ScriptedModelProvider(()),
        title_provider=title_provider,
        generate_titles=True,
        clock=lambda: NOW,
        id_factory=ids(),
        workspace_runtime=FakeWorkspaceRuntime(),
        run_scheduled_turns=run_scheduled_turns,
    )
    return service, repository


def test_auto_title_appends_event_and_updates_session() -> None:
    async def scenario() -> None:
        provider = BlockingTitleProvider()
        provider.release.set()
        service, repository = make_service(title_provider=provider)

        started = await service.start_session(
            title="临时标题",
            repository_ref=None,
            test_command=("python", "-m", "pytest", "-q"),
            initial_message="修复登录流程",
            idempotency_key="start-auto-title",
        )
        await service.wait_for_title_tasks()

        session = await repository.get_session(started.session.id)
        events = await repository.list_events(started.session.id)
        assert session is not None
        assert session.title == "自动名称"
        assert events[-1].type is EventType.SESSION_TITLE_UPDATED
        assert events[-1].payload == {
            "old_title": "临时标题",
            "title": "自动名称",
            "source": "AUTO",
        }

    asyncio.run(scenario())


def test_manual_rename_prevents_older_auto_title() -> None:
    async def scenario() -> None:
        provider = BlockingTitleProvider()
        service, _ = make_service(title_provider=provider)
        started = await service.start_session(
            title="临时标题",
            repository_ref=None,
            test_command=("python", "-m", "pytest", "-q"),
            initial_message="修复登录流程",
            idempotency_key="start-title-race",
        )
        await provider.started.wait()

        renamed = await service.rename_session(
            started.session.id,
            title="手动名称",
            expected_session_version=started.session.version,
            idempotency_key="rename-title-race",
        )
        provider.release.set()
        await service.wait_for_title_tasks()

        current = await service.get_session(started.session.id)
        assert renamed.title == "手动名称"
        assert current.title == "手动名称"

    asyncio.run(scenario())


def test_title_failure_keeps_temporary_title() -> None:
    async def scenario() -> None:
        service, _ = make_service(title_provider=FailingTitleProvider())
        started = await service.start_session(
            title="临时标题",
            repository_ref=None,
            test_command=("python", "-m", "pytest", "-q"),
            initial_message="修复登录流程",
            idempotency_key="start-title-failure",
        )
        await service.wait_for_title_tasks()

        current = await service.get_session(started.session.id)
        assert current.title == "临时标题"

    asyncio.run(scenario())
