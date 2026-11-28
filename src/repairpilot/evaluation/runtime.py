import shutil
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from uuid import UUID

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.run import RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceSpec
from repairpilot.evaluation.baselines import EvaluationWorkspace
from repairpilot.evaluation.fixtures import PreparedFixture


class LocalEvaluationWorkspaceFactory:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime],
        image: str = "repairpilot-sandbox:py314-v1",
    ) -> None:
        self._clock = clock
        self._image = image
        self._id_value = 100_000
        self._roots: dict[UUID, Path] = {}

    def _next_id(self) -> UUID:
        self._id_value += 1
        return UUID(int=self._id_value)

    async def create(self, fixture: PreparedFixture) -> EvaluationWorkspace:
        root = Path(tempfile.mkdtemp(prefix="repairpilot-evaluation-"))
        handles = WorkspaceHandleStore()
        runtime = LocalWorkspaceProvider(
            sources={fixture.task.id: fixture.source},
            workspace_root=root / "workspaces",
            handles=handles,
            clock=self._clock,
            id_factory=self._next_id,
        )
        workspace = await runtime.create(
            WorkspaceSpec(
                repo_ref=fixture.task.id,
                base_commit=fixture.base_commit,
                allowed_paths=fixture.task.allowed_paths,
            )
        )
        run = new_run(
            run_id=self._next_id(),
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
            created_at=self._clock(),
        )
        artifacts = LocalArtifactStore(
            LocalArtifactWriter(
                artifact_root=root / "artifacts",
                id_factory=self._next_id,
                clock=self._clock,
            )
        )
        sandbox = DockerSandboxProvider(
            handles=handles,
            artifacts=artifacts,
            image=self._image,
            limits=SandboxLimits(
                cpu=1.0,
                memory_bytes=512 * 1024 * 1024,
                pids=64,
                max_file_bytes=1_048_576,
                max_open_files=128,
            ),
        )
        self._roots[workspace.workspace_id] = root
        return EvaluationWorkspace(
            fixture=fixture,
            handles=handles,
            runtime=runtime,
            workspace=workspace,
            sandbox=sandbox,
            artifacts=artifacts,
            run=run,
        )

    async def close(self, workspace: EvaluationWorkspace) -> None:
        root = self._roots.pop(workspace.workspace.workspace_id, None)
        try:
            await workspace.runtime.destroy(workspace.workspace)
        finally:
            if root is not None:
                shutil.rmtree(root, ignore_errors=True)
