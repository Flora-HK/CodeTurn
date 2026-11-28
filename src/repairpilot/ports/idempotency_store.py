from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from uuid import UUID


class IdempotencyDecision(StrEnum):
    CLAIMED = "CLAIMED"
    REPLAY = "REPLAY"
    IN_PROGRESS = "IN_PROGRESS"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True, slots=True)
class IdempotencyClaim:
    decision: IdempotencyDecision
    result_json: dict[str, Any] | None = None
    error_code: str | None = None


@runtime_checkable
class IdempotencyStore(Protocol):
    async def claim(
        self,
        scope: str,
        key: str,
        request_hash: str,
        *,
        now: datetime,
    ) -> IdempotencyClaim: ...

    async def complete(
        self,
        scope: str,
        key: str,
        *,
        run_id: UUID | None,
        result_json: dict[str, Any] | None,
        error_code: str | None,
        now: datetime,
    ) -> None: ...

    async def abandon(self, scope: str, key: str) -> None: ...
