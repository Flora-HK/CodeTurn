import asyncio
import shutil
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from uuid import UUID

from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.adapters.workspace.snapshot import clone_snapshot, snapshot_commit
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import WorkspaceUnavailable
from repairpilot.domain.workspace import (
    WorkspaceRef,
    WorkspaceSpec,
    transition_workspace,
)


class LocalWorkspaceProvider:
    def __init__(
        self,
        *,
        sources: Mapping[str, Path],
        workspace_root: Path,
        handles: WorkspaceHandleStore,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
    ) -> None:
        self._sources: dict[str, Path] = {}
        for repo_ref, source in sources.items():
            try:
                canonical = source.resolve(strict=True)
            except OSError as exc:
                raise WorkspaceUnavailable("workspace source is unavailable") from exc
            if not canonical.is_dir():
                raise WorkspaceUnavailable("workspace source is not a directory")
            self._sources[repo_ref] = canonical
        self._workspace_root = workspace_root.resolve()
        self._workspace_root.mkdir(parents=True, exist_ok=True)
        self._handles = handles
        self._clock = clock
        self._id_factory = id_factory

    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        source = self._sources.get(spec.repo_ref)
        if source is None:
            raise WorkspaceUnavailable("workspace source is not registered")
        try:
            if source.resolve(strict=True) != source or not source.is_dir():
                raise WorkspaceUnavailable("workspace source is unavailable")
        except OSError as exc:
            raise WorkspaceUnavailable("workspace source is unavailable") from exc

        workspace_id = self._id_factory()
        run_root = self._workspace_root / str(workspace_id)
        repo_root = run_root / "repo"
        artifacts_root = run_root / "artifacts"
        if run_root.exists():
            raise WorkspaceUnavailable("workspace identifier already exists")
        try:
            commit = await asyncio.to_thread(
                clone_snapshot,
                source,
                repo_root,
                spec.base_commit,
            )
            artifacts_root.mkdir(parents=True)
            handle = WorkspaceHandle(
                workspace_id=workspace_id,
                repo_root=repo_root,
                artifacts_root=artifacts_root,
            )
            self._handles.add(handle)
            reference = WorkspaceRef(
                workspace_id=workspace_id,
                kind=WorkspaceKind.DOCKER,
                state=WorkspaceState.CREATING,
                base_commit=commit,
                created_at=self._clock(),
            )
            return transition_workspace(reference, WorkspaceState.READY)
        except WorkspaceUnavailable:
            shutil.rmtree(run_root, ignore_errors=True)
            try:
                self._handles.remove(workspace_id)
            except WorkspaceUnavailable:
                pass
            raise
        except Exception:
            shutil.rmtree(run_root, ignore_errors=True)
            try:
                self._handles.remove(workspace_id)
            except WorkspaceUnavailable:
                pass
            raise WorkspaceUnavailable("workspace snapshot could not be created") from None

    async def destroy(self, workspace: WorkspaceRef) -> None:
        handle = self._handles.get(workspace.workspace_id)
        if workspace.state is not WorkspaceState.READY:
            raise WorkspaceUnavailable("workspace is not ready for destruction")
        transition_workspace(workspace, WorkspaceState.STOPPING)
        try:
            await asyncio.to_thread(shutil.rmtree, handle.repo_root.parent)
        except OSError as exc:
            raise WorkspaceUnavailable("workspace could not be destroyed") from exc
        self._handles.remove(workspace.workspace_id)

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        if workspace.state is not WorkspaceState.READY:
            raise WorkspaceUnavailable("workspace is not ready")
        run_root = self._workspace_root / str(workspace.workspace_id)
        repo_root = run_root / "repo"
        artifacts_root = run_root / "artifacts"
        if not repo_root.is_dir() or not artifacts_root.is_dir():
            raise WorkspaceUnavailable("workspace snapshot is missing")
        try:
            commit = await asyncio.to_thread(snapshot_commit, repo_root)
        except WorkspaceUnavailable:
            raise
        if commit != workspace.base_commit:
            raise WorkspaceUnavailable("workspace commit does not match")
        try:
            self._handles.get(workspace.workspace_id)
        except WorkspaceUnavailable:
            self._handles.add(
                WorkspaceHandle(
                    workspace_id=workspace.workspace_id,
                    repo_root=repo_root,
                    artifacts_root=artifacts_root,
                )
            )
        return workspace
