from repairpilot.application.idempotency import canonical_request_hash


def test_request_hash_is_stable_across_mapping_order() -> None:
    first = {"task": "fix", "budget": {"max_steps": 8, "max_cost_usd": "0.25"}}
    second = {"budget": {"max_cost_usd": "0.25", "max_steps": 8}, "task": "fix"}

    assert canonical_request_hash(first) == canonical_request_hash(second)
    assert len(canonical_request_hash(first)) == 64


def test_request_hash_distinguishes_payloads() -> None:
    assert canonical_request_hash({"task": "first"}) != canonical_request_hash({"task": "second"})
