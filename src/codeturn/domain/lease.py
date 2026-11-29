from datetime import datetime
from uuid import UUID

from codeturn.domain.base import DomainModel


class TurnLease(DomainModel):
    turn_id: UUID
    owner_id: UUID
    expires_at: datetime
