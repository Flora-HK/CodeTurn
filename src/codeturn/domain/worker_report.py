from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel


class WorkerTestClaim(DomainModel):
    command: tuple[str, ...]
    exit_code: int
    tests_passed: int = Field(ge=0)
    tests_failed: int = Field(ge=0)


class WorkerReport(DomainModel):
    assignment_id: UUID
    status: Literal["COMPLETED", "BLOCKED", "FAILED"]
    summary: str
    changed_files: tuple[str, ...] = ()
    tests: tuple[WorkerTestClaim, ...] = ()
    evidence_event_ids: tuple[UUID, ...] = ()
    artifact_ids: tuple[UUID, ...] = ()
    workspace_generation: int = Field(ge=0)
    policy_digest: str
    capability_digest: str
    blockers: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


class WorkerVerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    BLOCKED = "BLOCKED"


class WorkerVerificationFinding(DomainModel):
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class WorkerReportVerification(DomainModel):
    status: WorkerVerificationStatus
    findings: tuple[WorkerVerificationFinding, ...] = ()
