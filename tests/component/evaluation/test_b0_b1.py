import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.enums import RunStatus
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import RunSpec, new_run
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec
from repairpilot.evaluation.baselines import (
    EvaluationWorkspace,
    run_b0,
    run_b1,
    run_b2,
)
from repairpilot.evaluation.fixtures import prepare_fixture

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]


class SuccessfulSandbox:
    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        _ = workspace, run_id, command, timeout_seconds, max_output_bytes
        return CommandResult(
            exit_code=0,
            timed_out=False,
            duration_ms=5,
            stdout_summary="1 passed",
        )


async def workspace_for(tmp_path: Path) -> EvaluationWorkspace:
    fixture = prepare_fixture(ROOT / "evaluation" / "tasks" / "null-guard", tmp_path / "prepared")
    handles = WorkspaceHandleStore()
    runtime = LocalWorkspaceProvider(
        sources={"null-guard": fixture.source},
        workspace_root=tmp_path / "workspaces",
        handles=handles,
        clock=lambda: NOW,
        id_factory=lambda: UUID(int=9_001),
    )
    workspace_ref = await runtime.create(
        WorkspaceSpec(repo_ref="null-guard", base_commit=fixture.base_commit)
    )
    run = new_run(
        run_id=UUID(int=9_002),
        spec=RunSpec(
            task=fixture.task.task,
            repo_ref="null-guard",
            base_commit=fixture.base_commit,
            test_command=fixture.task.test_command,
            allowed_paths=fixture.task.allowed_paths,
            provider_profile="mock",
        ),
        budget=fixture.task.budget,
        workspace_ref=workspace_ref,
        created_at=NOW,
    )
    artifacts = LocalArtifactStore(
        LocalArtifactWriter(
            artifact_root=tmp_path / "artifacts",
            id_factory=iter(UUID(int=9_100 + index) for index in range(20)).__next__,
            clock=lambda: NOW,
        )
    )
    return EvaluationWorkspace(
        fixture=fixture,
        handles=handles,
        runtime=runtime,
        workspace=workspace_ref,
        sandbox=SuccessfulSandbox(),
        artifacts=artifacts,
        run=run,
    )


def test_b0_applies_reference_patch_and_passes_tests(tmp_path: Path) -> None:
    async def scenario() -> None:
        workspace = await workspace_for(tmp_path)
        result = await run_b0(workspace)
        assert result.status is RunStatus.COMPLETED, result.failure_category
        assert result.test_passed is True
        assert result.patch_applied is True
        assert result.oracle is True
        assert result.model_calls == 0
        assert result.patch_artifact_id is not None

    asyncio.run(scenario())


def test_b1_calls_provider_once_and_applies_single_patch(tmp_path: Path) -> None:
    async def scenario() -> None:
        workspace = await workspace_for(tmp_path)
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=workspace.fixture.task.single_prompt_action.model_dump_json(),
                    input_tokens=20,
                    output_tokens=10,
                    model="scripted",
                ),
            )
        )

        result = await run_b1(workspace, provider)

        assert result.status is RunStatus.COMPLETED, result.failure_category
        assert result.test_passed is True
        assert result.model_calls == 1
        assert result.input_tokens == 20
        assert result.output_tokens == 10
        assert result.oracle is False
        assert workspace.fixture.task.task in provider.requests[0].messages[-1].content

    asyncio.run(scenario())


def test_b2_runs_existing_loop_with_deterministic_actions(tmp_path: Path) -> None:
    async def scenario() -> None:
        workspace = await workspace_for(tmp_path)
        provider = ScriptedModelProvider(
            tuple(
                ModelResponse(
                    content=action.model_dump_json(),
                    input_tokens=1,
                    output_tokens=1,
                    model="scripted",
                )
                for action in workspace.fixture.task.mock_actions
            )
        )

        result = await run_b2(workspace, provider)

        assert result.status is RunStatus.COMPLETED, result.failure_category
        assert result.test_passed is True
        assert result.model_calls == len(workspace.fixture.task.mock_actions)
        assert result.tool_calls == 3
        assert result.patch_artifact_id is not None
        assert result.oracle is False

    asyncio.run(scenario())
