from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel, ProtocolVersion
from codeturn.domain.enums import EventType
from codeturn.domain.tracing import current_trace_id


class SessionEvent(DomainModel):
    event_id: UUID
    session_id: UUID
    turn_id: UUID | None = None
    step_id: UUID | None = None
    sequence: int = Field(ge=1)
    type: EventType
    schema_version: ProtocolVersion = "codeturn-v1"
    created_at: datetime
    payload: dict[str, Any] = Field(default_factory=dict)
    causation_id: UUID | None = None
    correlation_id: UUID | None = Field(default_factory=current_trace_id)
