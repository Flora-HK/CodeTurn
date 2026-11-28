from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.lease import RunLease

RUN_ID = UUID("00000000-0000-4000-8000-000000001401")
OWNER_ID = UUID("00000000-0000-4000-8000-000000001402")


def test_run_lease_requires_aware_expiry() -> None:
    with pytest.raises(ValidationError):
        RunLease(
            run_id=RUN_ID,
            owner_id=OWNER_ID,
            expires_at=datetime(2026, 11, 28, 12),
        )


def test_run_lease_is_frozen() -> None:
    lease = RunLease(
        run_id=RUN_ID,
        owner_id=OWNER_ID,
        expires_at=datetime(2026, 11, 28, 12, tzinfo=UTC),
    )
    with pytest.raises(ValidationError):
        lease.owner_id = UUID(int=1)
