from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

ProtocolVersion = Literal["codeturn-v1"]


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UtcDateTimeMixin(DomainModel):
    @field_validator("created_at", "updated_at", "completed_at", check_fields=False)
    @classmethod
    def require_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(UTC)


JsonObject = dict[str, Any]
