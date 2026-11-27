from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.enums import ArtifactKind


class ArtifactRef(DomainModel):
    artifact_id: UUID
    run_id: UUID
    kind: ArtifactKind
    media_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    storage_ref: str = Field(min_length=1, max_length=1_024)
    created_at: UtcDateTime
