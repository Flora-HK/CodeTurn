import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import TestStatus


class EvidenceFacts(DomainModel):
    tool_calls: tuple[str, ...] = Field(default=(), max_length=200)
    modified_files: tuple[str, ...] = Field(default=(), max_length=1000)
    repository_facts: tuple[str, ...] = Field(default=(), max_length=200)
    last_test_status: TestStatus = TestStatus.UNKNOWN
    failed_attempts: tuple[str, ...] = Field(default=(), max_length=100)


class SemanticContextSummary(DomainModel):
    goal: str = Field(min_length=1, max_length=8000)
    confirmed_decisions: tuple[str, ...] = Field(default=(), max_length=100)
    constraints: tuple[str, ...] = Field(default=(), max_length=100)
    open_questions: tuple[str, ...] = Field(default=(), max_length=100)
    next_actions: tuple[str, ...] = Field(default=(), max_length=100)
    source_event_range: tuple[
        Annotated[int, Field(ge=0)],
        Annotated[int, Field(ge=0)],
    ]

    @model_validator(mode="after")
    def validate_source_range(self) -> SemanticContextSummary:
        start, end = self.source_event_range
        if start > end:
            raise ValueError("source_event_range start cannot exceed end")
        return self


class ContextSummary(DomainModel):
    schema_version: Literal["context-summary-v2"] = "context-summary-v2"
    goal: str
    confirmed_decisions: tuple[str, ...]
    constraints: tuple[str, ...]
    repository_facts: tuple[str, ...]
    modified_files: tuple[str, ...]
    last_test_status: TestStatus
    failed_attempts: tuple[str, ...]
    open_questions: tuple[str, ...]
    next_actions: tuple[str, ...]
    source_event_range: tuple[int, int]
    workspace_generation: int = Field(default=0, ge=0)
    manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    compaction_level: int = Field(default=4, ge=0, le=5)
    summary_artifact_id: UUID | None = None

    @model_validator(mode="after")
    def validate_source_range(self) -> ContextSummary:
        start, end = self.source_event_range
        if start < 0 or start > end:
            raise ValueError("source_event_range is invalid")
        return self

    def render(self) -> str:
        return self.model_dump_json()

    @property
    def has_valid_manifest_hash(self) -> bool:
        return self.manifest_hash == self.compute_manifest_hash()

    def compute_manifest_hash(self) -> str:
        payload = self.model_dump(
            mode="json",
            exclude={"manifest_hash", "summary_artifact_id"},
        )
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class ContextSummaryRequest(DomainModel):
    goal_hint: str = Field(default="Continue the session", max_length=8000)
    messages: tuple[str, ...] = Field(default=(), max_length=200)
    user_messages: tuple[str, ...] = Field(default=(), max_length=200)
    facts: EvidenceFacts
    source_event_range: tuple[int, int]
