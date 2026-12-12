import asyncio
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.workspace.handles import (
    WorkspaceHandle,
    WorkspaceHandleStore,
    WorkspaceUnavailable,
)
from codeturn.adapters.workspace.snapshot import (
    clone_snapshot,
    commit_is_ancestor,
    commit_workspace,
    initialize_empty_snapshot,
    snapshot_commit,
)
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.workspace import WorkspaceRef, WorkspaceSpec


class LocalWorkspaceRuntime:
    def __init__(
        self,
        *,
        allowed_root: Path,
        workspace_root: Path,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        handles: WorkspaceHandleStore | None = None,
    ) -> None:
        try:
            self._allowed_root = allowed_root.resolve(strict=True)
        except OSError as exc:
            raise WorkspaceUnavailable("allowed workspace root is unavailable") from exc
        self._workspace_root = workspace_root.resolve()
        self._workspace_root.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._id_factory = id_factory
        self._handles = handles or WorkspaceHandleStore()

    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        source = (
            self._source_for(spec.repository_ref)
            if spec.repository_ref is not None
            else None
        )
        workspace_id = self._id_factory()
        workspace_root = self._workspace_root / str(workspace_id)
        repo_root = workspace_root / "repo"
        temp_root = workspace_root / "tmp"
        if workspace_root.exists():
            raise WorkspaceUnavailable("workspace identifier already exists")
        try:
            commit = (
                await asyncio.to_thread(
                    clone_snapshot,
                    source,
                    repo_root,
                    spec.base_commit,
                )
                if source is not None
                else await asyncio.to_thread(initialize_empty_snapshot, repo_root)
            )
            temp_root.mkdir(parents=True)
            self._handles.add(
                WorkspaceHandle(
                    workspace_id=workspace_id,
                    repo_root=repo_root,
                    temp_root=temp_root,
                )
            )
            return WorkspaceRef(
                workspace_id=workspace_id,
                state=WorkspaceState.READY,
                base_commit=commit,
                head_commit=commit,
                generation=0,
                created_at=self._clock(),
            )
        except Exception as exc:
            shutil.rmtree(workspace_root, ignore_errors=True)
            self._handles.remove(workspace_id)
            if isinstance(exc, WorkspaceUnavailable):
                raise
            raise WorkspaceUnavailable("workspace snapshot could not be created") from exc

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        workspace_root = self._workspace_root / str(workspace.workspace_id)
        repo_root = workspace_root / "repo"
        temp_root = workspace_root / "tmp"
        if not repo_root.is_dir() or not temp_root.is_dir():
            return workspace.model_copy(update={"state": WorkspaceState.UNAVAILABLE})
        try:
            commit = await asyncio.to_thread(snapshot_commit, repo_root)
        except WorkspaceUnavailable:
            return workspace.model_copy(update={"state": WorkspaceState.UNAVAILABLE})
        if (
            workspace.head_commit is not None
            and commit != workspace.head_commit
        ) or not await asyncio.to_thread(
            commit_is_ancestor,
            repo_root,
            workspace.base_commit,
            commit,
        ):
            return workspace.model_copy(update={"state": WorkspaceState.UNAVAILABLE})
        generation = workspace.generation
        if workspace.head_commit is None and commit != workspace.base_commit:
            generation = max(generation, 1)
        self._handles.add(
            WorkspaceHandle(
                workspace_id=workspace.workspace_id,
                repo_root=repo_root,
                temp_root=temp_root,
            )
        )
        return workspace.model_copy(
            update={
                "state": WorkspaceState.READY,
                "head_commit": commit,
                "generation": generation,
            }
        )

    async def destroy(self, workspace: WorkspaceRef) -> None:
        handle = self._handles.get(workspace.workspace_id)
        await asyncio.to_thread(shutil.rmtree, handle.repo_root.parent)
        self._handles.remove(workspace.workspace_id)

    async def commit(self, workspace: WorkspaceRef) -> str:
        handle = self._handles.get(workspace.workspace_id)
        return await asyncio.to_thread(commit_workspace, handle.repo_root)

    def handle_for(self, workspace: WorkspaceRef) -> WorkspaceHandle:
        return self._handles.get(workspace.workspace_id)

    @property
    def handles(self) -> WorkspaceHandleStore:
        return self._handles

    def _source_for(self, repository_ref: str) -> Path:
        if not repository_ref.startswith("local:"):
            raise WorkspaceUnavailable("repository reference is not allowed")
        relative = Path(repository_ref.removeprefix("local:"))
        if relative.is_absolute() or ".." in relative.parts or "\\" in str(relative):
            raise WorkspaceUnavailable("repository path is not allowed")
        try:
            source = (self._allowed_root / relative).resolve(strict=True)
        except OSError as exc:
            raise WorkspaceUnavailable("repository source is unavailable") from exc
        if not source.is_dir() or not source.is_relative_to(self._allowed_root):
            raise WorkspaceUnavailable("repository path is not allowed")
        return source
