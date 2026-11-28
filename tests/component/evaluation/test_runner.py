import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.run import RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceSpec
from repairpilot.evaluation.baselines import EvaluationWorkspace
from repairpilot.evaluation.fixtures import PreparedFixture
from repairpilot.evaluation.loader import load_task
from repairpilot.evaluation.runner import EvaluationRunner, write_reports
from tests.component.evaluation.test_b0_b1 import SuccessfulSandbox

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]


class LocalWorkspaceFactory:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.index = 0

    async def create(self, fixture: PreparedFixture) -> EvaluationWorkspace:
        self.index += 1
        case_root = self.root / f"case-{self.index}"
        handles = WorkspaceHandleStore()
        runtime = LocalWorkspaceProvider(
            sources={fixture.task.id: fixture.source},
            workspace_root=case_root / "workspaces",
            handles=handles,
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=20_000 + self.index),
        )
        workspace = await runtime.create(
            WorkspaceSpec(
                repo_ref=fixture.task.id,
                base_commit=fixture.base_commit,
                allowed_paths=fixture.task.allowed_paths,
            )
        )
        run = new_run(
            run_id=UUID(int=21_000 + self.index),
            spec=RunSpec(
                task=fixture.task.task,
                repo_ref=fixture.task.id,
                base_commit=fixture.base_commit,
                test_command=fixture.task.test_command,
                allowed_paths=fixture.task.allowed_paths,
                provider_profile="mock",
            ),
            budget=fixture.task.budget,
            workspace_ref=workspace,
            created_at=NOW,
        )
        artifacts = LocalArtifactStore(
            LocalArtifactWriter(
                artifact_root=case_root / "artifacts",
                id_factory=iter(
                    UUID(int=22_000 + self.index * 100 + item) for item in range(100)
                ).__next__,
                clock=lambda: NOW,
            )
        )
        return EvaluationWorkspace(
            fixture=fixture,
            handles=handles,
            runtime=runtime,
            workspace=workspace,
            sandbox=SuccessfulSandbox(),
            artifacts=artifacts,
            run=run,
        )

    async def close(self, workspace: EvaluationWorkspace) -> None:
        await workspace.runtime.destroy(workspace.workspace)


def test_runner_executes_all_baselines_and_writes_safe_reports(tmp_path: Path) -> None:
    async def scenario() -> None:
        task = load_task(ROOT / "evaluation" / "tasks" / "null-guard")
        runner = EvaluationRunner(
            suite_root=ROOT / "evaluation" / "tasks",
            workspace_factory=LocalWorkspaceFactory(tmp_path / "runs"),
            provider_factory=None,
            started_at=NOW,
        )

        evaluation = await runner.run(
            (task,),
            ("b0", "b1", "b2"),
            provider_profile="mock",
        )
        json_path, markdown_path = write_reports(evaluation, tmp_path / "reports")
        payload = json.loads(json_path.read_text(encoding="utf-8"))

        assert {item["baseline"] for item in payload["results"]} == {"b0", "b1", "b2"}
        assert all(item["status"] == "COMPLETED" for item in payload["results"])
        assert "null-guard" in markdown_path.read_text(encoding="utf-8")
        assert "api_key" not in json_path.read_text(encoding="utf-8")
        assert str(tmp_path) not in json_path.read_text(encoding="utf-8")

    asyncio.run(scenario())
