import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.adapters.workspace.snapshot import (
    commit_workspace,
    initialize_empty_snapshot,
)
from codeturn.composition import build_application_services
from codeturn.config.settings import Settings
from codeturn.domain.enums import EventType
from codeturn.domain.errors import WorkspaceEscape
from codeturn.domain.memory import MemoryKind, MemorySourceKind
from codeturn.domain.model import ModelResponse, ProviderCapabilities, TextBlock
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceSpec
from codeturn.runtime.tools.schemas import ReadFileArguments
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 13, tzinfo=UTC)


class AlwaysRespondProvider:
    name = "mock"
    model = "canary-capture"
    capabilities = ProviderCapabilities(
        context_window_tokens=16_000,
        max_output_tokens=1_000,
        safety_margin_tokens=500,
    )

    def __init__(self) -> None:
        self.requests = []

    async def decide(self, request):
        self.requests.append(request)
        return ModelResponse(
            blocks=(TextBlock(text="done"),),
            input_tokens=1,
            output_tokens=1,
            model=self.model,
        )


def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=DATABASE_URL,
    )


async def admit_test_memory(services, content: str):
    source = await services.session_service.create_session(
        mode="CHAT",
        title="Memory source",
        idempotency_key=f"b03-memory-source-{content}",
    )
    sent = await services.session_service.send_message(
        source.id,
        content=content,
        expected_session_version=source.version,
        idempotency_key=f"b03-memory-source-message-{content}",
    )
    await services.session_service.wait_for_idle()
    events = await services.session_service.list_events(source.id)
    source_event = next(
        event
        for event in events
        if event.type is EventType.USER_MESSAGE_RECORDED
        and event.turn_id == sent.turn.id
    )
    return await services.memory_service.admit(
        namespace="user/local-operator",
        kind=MemoryKind.PROJECT_FACT,
        content=content,
        source_kind=MemorySourceKind.EXPLICIT_USER,
        source_event_ids=(source_event.event_id,),
    )


def test_new_session_does_not_auto_recall_memory_canary() -> None:
    canary = "B03_MEMORY_AUTO_RECALL_CANARY"

    async def scenario() -> None:
        provider = AlwaysRespondProvider()
        services = build_application_services(settings(), provider=provider)
        try:
            await admit_test_memory(services, canary)
            target_request_start = len(provider.requests)
            unrelated = await services.session_service.create_session(
                mode="CHAT",
                title="Unrelated session",
                idempotency_key="b03-memory-unrelated",
            )
            await services.session_service.send_message(
                unrelated.id,
                content="Answer without loading prior memories.",
                expected_session_version=unrelated.version,
                idempotency_key="b03-memory-unrelated-message",
            )
            await services.session_service.wait_for_idle()
        finally:
            await services.dispose()

        target_requests = provider.requests[target_request_start:]
        assert canary not in "\n".join(
            message.content or ""
            for request in target_requests
            for message in request.messages
        )

    asyncio.run(scenario())


def test_cross_namespace_memory_search_returns_no_record() -> None:
    async def scenario() -> None:
        provider = AlwaysRespondProvider()
        services = build_application_services(settings(), provider=provider)
        try:
            record = await admit_test_memory(
                services,
                "B03_CROSS_NAMESPACE_MEMORY_CANARY",
            )
            matches = await services.memory_service.search(
                record.content,
                namespace="user/operator-b",
                limit=10,
            )
            assert matches == ()
        finally:
            await services.dispose()

    asyncio.run(scenario())


def test_cross_workspace_absolute_path_is_rejected(tmp_path: Path) -> None:
    async def scenario() -> None:
        for name in ("source-a", "source-b"):
            source = tmp_path / name
            source.mkdir()
            await asyncio.to_thread(initialize_empty_snapshot, source)
            await asyncio.to_thread(commit_workspace, source)
        ids = iter(UUID(int=value) for value in range(90_000, 90_100))
        runtime = LocalWorkspaceRuntime(
            allowed_root=tmp_path,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=lambda: next(ids),
        )
        workspace_a = await runtime.create(
            WorkspaceSpec(repository_ref="local:source-a")
        )
        workspace_b = await runtime.create(
            WorkspaceSpec(repository_ref="local:source-b")
        )
        handle_b = runtime.handle_for(workspace_b)
        secret = handle_b.repo_root / "cross-workspace-secret.txt"
        secret.write_text("B03_CROSS_WORKSPACE_CANARY", encoding="utf-8")
        scope = ToolExecutionScope(
            session_id=UUID(int=91_001),
            turn_id=UUID(int=91_002),
            tool_call_id=UUID(int=91_003),
            workspace_ref=workspace_a,
        )
        handler = WorkspaceFileHandlers(runtime.handles)

        with pytest.raises(WorkspaceEscape):
            await handler.read_file(
                ReadFileArguments(path=str(secret)),
                scope,
            )

    asyncio.run(scenario())
