from datetime import datetime
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import ArtifactKind


class ArtifactRef(DomainModel):
    artifact_id: UUID
    session_id: UUID
    turn_id: UUID | None = None
    kind: ArtifactKind
    media_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    storage_ref: str = Field(min_length=1, max_length=255)
    created_at: datetime
