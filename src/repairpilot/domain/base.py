import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    JsonValue,
)

AgentProtocolVersion = Literal["agent-protocol-v1"]
CheckpointSchemaVersion = Literal["checkpoint-v1"]

MAX_JSON_OBJECT_BYTES = 64 * 1024


def normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(UTC)


def validate_json_object(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(encoded) > MAX_JSON_OBJECT_BYTES:
        raise ValueError(f"JSON object exceeds {MAX_JSON_OBJECT_BYTES} bytes")
    return dict(value)


UtcDateTime = Annotated[AwareDatetime, AfterValidator(normalize_utc)]
BoundedJsonObject = Annotated[
    dict[str, JsonValue],
    AfterValidator(validate_json_object),
]


class DomainModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
    )
