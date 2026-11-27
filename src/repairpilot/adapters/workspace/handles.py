from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from repairpilot.domain.errors import WorkspaceUnavailable


@dataclass(frozen=True, slots=True)
class WorkspaceHandle:
    workspace_id: UUID
    repo_root: Path
    artifacts_root: Path


class WorkspaceHandleStore:
    def __init__(self) -> None:
        self._handles: dict[UUID, WorkspaceHandle] = {}

    def add(self, handle: WorkspaceHandle) -> None:
        if handle.workspace_id in self._handles:
            raise WorkspaceUnavailable("workspace handle already exists")
        self._handles[handle.workspace_id] = handle

    def get(self, workspace_id: UUID) -> WorkspaceHandle:
        try:
            return self._handles[workspace_id]
        except KeyError as exc:
            raise WorkspaceUnavailable("workspace handle is unavailable") from exc

    def remove(self, workspace_id: UUID) -> WorkspaceHandle:
        try:
            return self._handles.pop(workspace_id)
        except KeyError as exc:
            raise WorkspaceUnavailable("workspace handle is unavailable") from exc
