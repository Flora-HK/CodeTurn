from typing import Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import PolicyDecision, ToolRisk


class ToolManifest(DomainModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=1000)
    source: Literal["builtin", "mcp", "skill"] = "builtin"
    version: str = Field(default="1", min_length=1, max_length=64)
    risk: ToolRisk
    decision: PolicyDecision
    has_side_effects: bool


class RepositorySearchHit(DomainModel):
    path: str
    line: int = Field(ge=1)
    preview: str = Field(max_length=500)


class RepositorySearchEvidence(DomainModel):
    query: str = Field(min_length=1, max_length=512)
    hits: tuple[RepositorySearchHit, ...] = Field(default=(), max_length=200)
    truncated: bool = False


class SkillContext(DomainModel):
    skill_id: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    instructions: tuple[str, ...] = Field(default=(), max_length=100)
    resource_artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
