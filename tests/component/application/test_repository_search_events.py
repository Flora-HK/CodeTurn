import asyncio
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.wiring import build_workspace_tool_handlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import EventType
from codeturn.domain.errors import DomainError, ErrorCode
from codeturn.domain.extensions import RepositorySearchHit
from codeturn.domain.model import ModelResponse
from codeturn.domain.tracing import trace_scope
from codeturn.runtime.tools.registry import ToolRuntime
from codeturn.runtime.tools.schemas import SearchRepositoryResult

NOW = datetime(2026, 12, 5, 18, tzinfo=UTC)
TRACE_ID = UUID("33333333-3333-4333-8333-333333333333")


class UnusedArtifacts:
    async def put(self, **_values):
        raise AssertionError("artifact store is not used by this scenario")


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 1500

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def make_repo(root: Path) -> None:
    repo = root / "demo"
    repo.mkdir()
    subprocess.run(("git", "-C", str(repo), "init", "-b", "main"), check=True, capture_output=True)
    subprocess.run(
        ("git", "-C", str(repo), "config", "user.name", "CodeTurn Test"),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ("git", "-C", str(repo), "config", "user.email", "test@example.invalid"),
        check=True,
        capture_output=True,
    )
    (repo / "service.py").write_text(
        "def search_service() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    subprocess.run(("git", "-C", str(repo), "add", "."), check=True, capture_output=True)
    subprocess.run(
        ("git", "-C", str(repo), "commit", "-m", "initial"),
        check=True,
        capture_output=True,
    )


def response(value: dict) -> ModelResponse:
    return ModelResponse(content=json.dumps(value), input_tokens=1, output_tokens=1)


async def run_repository_turn(tmp_path: Path, handler) -> list:
    sources = tmp_path / "sources"
    sources.mkdir()
    make_repo(sources)
    clock = Clock()
    workspace = LocalWorkspaceRuntime(
        allowed_root=sources,
        workspace_root=tmp_path / "workspaces",
        clock=clock,
        id_factory=ids(),
    )
    tools = ToolRuntime(
        handlers={
            **build_workspace_tool_handlers(
                files=WorkspaceFileHandlers(workspace.handles),
                git=WorkspaceGitHandlers(
                    handles=workspace.handles,
                    artifacts=UnusedArtifacts(),
                ),
            ),
            "search_repository": handler,
        }
    )
    provider = ScriptedModelProvider(
        (
            response(
                {
                    "type": "CALL_TOOL",
                    "schema_version": "codeturn-v1",
                    "tool_name": "search_repository",
                    "arguments": {"query": "find service"},
                    "reason": "Find service",
                }
            ),
            response(
                {
                    "type": "RESPOND",
                    "schema_version": "codeturn-v1",
                    "content": "Repository search finished.",
                }
            ),
        )
    )
    service = SessionService(
        repository=InMemorySessionRepository(),
        provider=provider,
        clock=clock,
        id_factory=ids(),
        workspace_runtime=workspace,
        tool_runtime=tools,
        artifact_store=None,
        run_scheduled_turns=True,
    )
    session = await service.create_session(
        mode="PROJECT",
        title="Search events",
        repository_ref="local:demo",
        test_command=("python", "-m", "pytest", "-q"),
        idempotency_key=f"create-t05-events-{tmp_path.name}",
    )
    await service.send_message(
        session.id,
        content="Find service",
        expected_session_version=session.version,
        idempotency_key=f"send-t05-events-{tmp_path.name}",
    )
    await service.wait_for_idle()
    events = await service.list_events(session.id)
    return [
        event
        for event in events
        if event.type
        in {
            EventType.REPOSITORY_INDEX_STARTED,
            EventType.REPOSITORY_INDEX_READY,
            EventType.REPOSITORY_INDEX_FAILED,
            EventType.REPOSITORY_SEARCH_PERFORMED,
            EventType.REPOSITORY_SEARCH_DEGRADED,
        }
    ]


def test_repository_search_records_index_search_degraded_and_trace_events(
    tmp_path: Path,
) -> None:
    async def search_repository(_arguments, _scope):
        _ = _arguments, _scope
        return SearchRepositoryResult(
            summary="found 1 repository chunk via hybrid+rerank",
            query="find service",
            strategy="hybrid+rerank",
            index_id="index-t05",
            degraded=True,
            missing_channels=("code_dense",),
            candidate_counts={"bm25": 1, "rrf": 1},
            hits=(
                RepositorySearchHit(
                    path="service.py",
                    start_line=1,
                    end_line=2,
                    symbol="search_service",
                    preview="def search_service",
                    bm25_rank=1,
                    rrf_score=0.5,
                ),
            ),
            duration_ms=12,
        )

    async def scenario() -> None:
        repository_events = await run_repository_turn(tmp_path, search_repository)
        assert {event.type for event in repository_events} == {
            EventType.REPOSITORY_INDEX_STARTED,
            EventType.REPOSITORY_INDEX_READY,
            EventType.REPOSITORY_SEARCH_PERFORMED,
            EventType.REPOSITORY_SEARCH_DEGRADED,
        }
        assert all(event.correlation_id == TRACE_ID for event in repository_events)
        performed = next(
            event
            for event in repository_events
            if event.type is EventType.REPOSITORY_SEARCH_PERFORMED
        )
        assert performed.payload["index_id"] == "index-t05"
        assert performed.payload["hit_count"] == 1

    with trace_scope(TRACE_ID):
        asyncio.run(scenario())


def test_repository_search_failure_records_index_failed_event(
    tmp_path: Path,
) -> None:
    async def failing_search(_arguments, _scope):
        _ = _arguments, _scope
        raise DomainError(
            "repository search failed",
            code=ErrorCode.REPOSITORY_SEARCH_FAILED,
        )

    async def scenario() -> None:
        repository_events = await run_repository_turn(tmp_path, failing_search)
        assert {event.type for event in repository_events} == {
            EventType.REPOSITORY_INDEX_STARTED,
            EventType.REPOSITORY_INDEX_FAILED,
        }
        failed = repository_events[-1]
        assert failed.payload["error_code"] == "REPOSITORY_SEARCH_FAILED"
        assert failed.correlation_id == TRACE_ID

    with trace_scope(TRACE_ID):
        asyncio.run(scenario())
