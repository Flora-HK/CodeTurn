import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.database.artifact_store import PostgresArtifactStore
from repairpilot.adapters.database.event_store import PostgresEventStore
from repairpilot.adapters.database.lease_store import PostgresLeaseStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.application.recovery import (
    RunRecoveryService,
    build_checkpoint_writer,
)
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.domain.workspace import WorkspaceSpec
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult
from tests.support.factories import make_run

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
WORKSPACE_ID = UUID(int=6_001)
OWNER_ID = UUID(int=6_002)


class InterruptingProvider:
    name = "interrupting"
    model = "interrupting"

    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        if self.calls == 1:
            return ModelResponse(
                content=ToolCallAction(
                    tool_name="read_file",
                    arguments={"path": "value.py", "end_line": 1},
                    reason="inspect",
                ).model_dump_json(),
                input_tokens=1,
                output_tokens=1,
            )
        raise KeyboardInterrupt


async def verified(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.NON_TEST,
        test_status=RunTestStatus.UNKNOWN,
    )


def id_factory(start: int = 6_100):
    value = start

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def make_repository(path: Path) -> str:
    import subprocess

    path.mkdir()
    commands = (
        ("git", "init", "-b", "main"),
        ("git", "config", "user.name", "RepairPilot Test"),
        ("git", "config", "user.email", "repairpilot@example.invalid"),
    )
    for command in commands:
        subprocess.run(
            (command[0], "-C", str(path), *command[1:]),
            check=True,
            capture_output=True,
        )
    (path / "value.py").write_text("value = 1\n", encoding="utf-8", newline="\n")
    subprocess.run(
        ("git", "-C", str(path), "add", "value.py"),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ("git", "-C", str(path), "commit", "-m", "baseline"),
        check=True,
        capture_output=True,
    )
    return subprocess.run(
        ("git", "-C", str(path), "rev-parse", "HEAD"),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


def test_interrupted_run_resumes_without_repeating_tool(
    tmp_path: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    source = tmp_path / "source"
    commit = make_repository(source)
    workspace_root = tmp_path / "workspaces"
    handles = WorkspaceHandleStore()
    workspace_runtime = LocalWorkspaceProvider(
        sources={"fixture": source},
        workspace_root=workspace_root,
        handles=handles,
        clock=lambda: NOW,
        id_factory=lambda: WORKSPACE_ID,
    )

    async def first_attempt() -> tuple[AgentRun, UUID]:
        workspace = await workspace_runtime.create(
            WorkspaceSpec(repo_ref="fixture", base_commit=commit)
        )
        run = make_run().model_copy(
            update={
                "workspace_ref": workspace,
                "spec": make_run().spec.model_copy(
                    update={"repo_ref": "fixture", "base_commit": commit}
                ),
            }
        )
        run_store = PostgresRunStore(session_factory)
        event_store = PostgresEventStore(session_factory)
        await run_store.save(run, expected_version=None)
        calls: list[DomainModel] = []

        async def handler(arguments: DomainModel, current: AgentRun) -> DomainModel:
            _ = current
            calls.append(arguments)
            return ReadFileResult(
                summary="read value",
                path="value.py",
                start_line=1,
                end_line=1,
                content="value = 1\n",
                made_progress=True,
            )

        loop = AgentLoop(
            provider=InterruptingProvider(),
            event_store=event_store,
            tool_registry=ToolRegistry(handlers={"read_file": handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=id_factory(),
            checkpoint_writer=build_checkpoint_writer(
                event_store=event_store,
                run_store=run_store,
            ),
        )
        with pytest.raises(KeyboardInterrupt):
            await loop.run(run)
        assert len(calls) == 1
        return run, run.id

    original_run, run_id = asyncio.run(first_attempt())

    async def recovery() -> tuple[AgentRun, int]:
        restored_handles = WorkspaceHandleStore()
        restored_workspace = LocalWorkspaceProvider(
            sources={"fixture": source},
            workspace_root=workspace_root,
            handles=restored_handles,
            clock=lambda: NOW,
            id_factory=lambda: WORKSPACE_ID,
        )
        run_store = PostgresRunStore(session_factory)
        event_store = PostgresEventStore(session_factory)
        writer = LocalArtifactWriter(
            artifact_root=tmp_path / "artifacts",
            id_factory=id_factory(),
            clock=lambda: NOW,
        )
        artifacts = PostgresArtifactStore(writer, session_factory)
        calls: list[DomainModel] = []

        async def handler(arguments: DomainModel, current: AgentRun) -> DomainModel:
            _ = current
            calls.append(arguments)
            return ReadFileResult(
                summary="unexpected",
                path="value.py",
                start_line=1,
                end_line=1,
                content="",
                made_progress=True,
            )

        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=FinishAction(summary="done").model_dump_json(),
                    input_tokens=1,
                    output_tokens=1,
                ),
            )
        )
        recovery_ids = id_factory(7_000)
        loop = AgentLoop(
            provider=provider,
            event_store=event_store,
            tool_registry=ToolRegistry(handlers={"read_file": handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=recovery_ids,
            checkpoint_writer=build_checkpoint_writer(
                event_store=event_store,
                run_store=run_store,
            ),
        )
        service = RunRecoveryService(
            run_store=run_store,
            event_store=event_store,
            lease_store=PostgresLeaseStore(session_factory),
            workspace_runtime=restored_workspace,
            artifact_store=artifacts,
            loop=loop,
            clock=lambda: NOW,
            id_factory=recovery_ids,
            heartbeat_interval_seconds=0.01,
        )
        result = await service.resume(run_id, OWNER_ID)
        events = await event_store.list_events(run_id, limit=1_000)
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))
        assert "RUN_RESUMED" in [event.type for event in events]
        return result, len(calls)

    result, repeated_calls = asyncio.run(recovery())
    assert result.status is RunStatus.COMPLETED
    assert repeated_calls == 0
    assert original_run.id == run_id
    assert (source / "value.py").read_text(encoding="utf-8") == "value = 1\n"
