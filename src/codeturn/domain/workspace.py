from datetime import datetime
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import WorkspaceState


class WorkspaceRef(DomainModel):
    workspace_id: UUID
    state: WorkspaceState = WorkspaceState.READY
    base_commit: str = Field(min_length=1, max_length=128)
    head_commit: str | None = Field(default=None, min_length=1, max_length=128)
    generation: int = Field(default=0, ge=0)
    created_at: datetime

    @property
    def current_head_commit(self) -> str:
        return self.head_commit or self.base_commit


class WorkspaceSpec(DomainModel):
    repository_ref: str | None = Field(default=None, min_length=1, max_length=1024)
    base_commit: str | None = Field(default=None, max_length=128)
    allowed_paths: tuple[str, ...] = Field(default=(), max_length=1000)
