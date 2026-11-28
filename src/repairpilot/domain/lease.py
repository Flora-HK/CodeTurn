from uuid import UUID

from repairpilot.domain.base import DomainModel, UtcDateTime


class RunLease(DomainModel):
    run_id: UUID
    owner_id: UUID
    expires_at: UtcDateTime
