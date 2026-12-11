from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from codeturn.domain.base import DomainModel, UtcDateTimeMixin


class MemoryScope(StrEnum):
    USER = "USER"
    PROJECT = "PROJECT"
    SESSION = "SESSION"
    AGENT = "AGENT"


class MemoryKind(StrEnum):
    USER_PREFERENCE = "USER_PREFERENCE"
    PROJECT_FACT = "PROJECT_FACT"
    CONFIRMED_DECISION = "CONFIRMED_DECISION"
    REFERENCE = "REFERENCE"
    FAILURE_PATTERN = "FAILURE_PATTERN"


class MemorySourceKind(StrEnum):
    EXPLICIT_USER = "EXPLICIT_USER"
    OPERATOR = "OPERATOR"
    VERIFIED_EVIDENCE = "VERIFIED_EVIDENCE"


class MemoryVerification(StrEnum):
    USER_CONFIRMED = "USER_CONFIRMED"
    OPERATOR_APPROVED = "OPERATOR_APPROVED"
    VERIFIED = "VERIFIED"


class MemoryStatus(StrEnum):
    ADMITTED = "ADMITTED"
    SUPERSEDED = "SUPERSEDED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class MemorySensitivity(StrEnum):
    PUBLIC = "PUBLIC"
    PROJECT_PRIVATE = "PROJECT_PRIVATE"
    SENSITIVE = "SENSITIVE"


class MemoryRecord(UtcDateTimeMixin):
    memory_id: UUID
    revision: int = Field(ge=1)
    namespace: str = Field(min_length=1, max_length=512)
    kind: MemoryKind
    content: str = Field(min_length=1, max_length=32_000)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_kind: MemorySourceKind
    source_event_ids: tuple[UUID, ...] = Field(min_length=1, max_length=100)
    source_artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    source_hashes: tuple[str, ...] = Field(min_length=1, max_length=200)
    valid_from: datetime
    valid_to: datetime | None = None
    supersedes: tuple[UUID, ...] = Field(default=(), max_length=100)
    superseded_by: UUID | None = None
    verification: MemoryVerification
    sensitivity: MemorySensitivity
    status: MemoryStatus = MemoryStatus.ADMITTED
    created_at: datetime
    updated_at: datetime

    @field_validator("namespace")
    @classmethod
    def namespace_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("namespace must not be blank")
        return value

    @field_validator("source_hashes")
    @classmethod
    def source_hashes_must_be_sha256(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(
            len(source_hash) != 64
            or any(character not in "0123456789abcdef" for character in source_hash)
            for source_hash in value
        ):
            raise ValueError("source hashes must be lowercase SHA-256 digests")
        return value

    @field_validator("valid_from", "valid_to")
    @classmethod
    def validity_timestamp_must_be_utc(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validity_window_must_be_ordered(self) -> MemoryRecord:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to cannot precede valid_from")
        if self.memory_id in self.supersedes:
            raise ValueError("memory cannot supersede itself")
        if self.superseded_by == self.memory_id:
            raise ValueError("memory cannot be superseded by itself")
        return self


class MemorySearchHit(DomainModel):
    record: MemoryRecord
    score: float = Field(ge=0)
