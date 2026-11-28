import pytest

from repairpilot.application.errors import IdempotencyKeyInvalid
from repairpilot.application.idempotency import canonical_request_hash
from repairpilot.application.runs import validate_idempotency_key


def test_request_hash_is_stable_across_mapping_order() -> None:
    first = {"task": "fix", "budget": {"max_steps": 8, "max_cost_usd": "0.25"}}
    second = {"budget": {"max_cost_usd": "0.25", "max_steps": 8}, "task": "fix"}

    assert canonical_request_hash(first) == canonical_request_hash(second)
    assert len(canonical_request_hash(first)) == 64


def test_request_hash_distinguishes_payloads() -> None:
    assert canonical_request_hash({"task": "first"}) != canonical_request_hash({"task": "second"})


@pytest.mark.parametrize(
    "value",
    ("too-short", "contains\ttab 123456", "a" * 129),
)
def test_invalid_idempotency_key_is_rejected(value: str) -> None:
    with pytest.raises(IdempotencyKeyInvalid):
        validate_idempotency_key(value)
