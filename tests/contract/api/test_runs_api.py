from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from repairpilot.application.runs import CreateRunCommand, RunOperationResult, RunService
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    WorkspaceKind,
    WorkspaceState,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.events import EmptyPayload, RunStartedEvent
from repairpilot.domain.run import RunOutcome, RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef
from tests.contract.api.conftest import client_for

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
RUN_ID = UUID(int=11_001)
HEADERS = {"Idempotency-Key": "create-key-00001"}


def completed_run():
    return new_run(
        run_id=RUN_ID,
        spec=RunSpec(
            task="fix the failing null check",
            repo_ref="fixture-null-guard",
            base_commit="abc123",
            test_command=("pytest", "-q"),
            provider_profile="mock",
        ),
        budget=RunBudget(
            max_steps=4,
            max_tool_calls=4,
            max_input_tokens=10_000,
            max_output_tokens=2_000,
            max_cost_usd=Decimal("1.00"),
            max_wall_time_seconds=3_600,
            no_progress_limit=2,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID(int=11_002),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.DESTROYED,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    ).model_copy(
        update={
            "status": RunStatus.COMPLETED,
            "version": 4,
            "completed_at": NOW,
            "outcome": RunOutcome(
                summary="verified",
                acceptance_kind=AcceptanceKind.NON_TEST,
                test_status=RunTestStatus.UNKNOWN,
            ),
        }
    )


@dataclass
class FakeRunService:
    run: Any = None
    command: CreateRunCommand | None = None
    cancel_args: dict[str, Any] | None = None
    resume_args: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.run is None:
            self.run = completed_run()

    async def create(
        self,
        command: CreateRunCommand,
        *,
        idempotency_key: str,
    ) -> RunOperationResult:
        _ = idempotency_key
        self.command = command
        return RunOperationResult(self.run, replayed=False)

    async def get(self, run_id: UUID):
        _ = run_id
        return self.run

    async def list_events(self, run_id: UUID, *, after_sequence: int, limit: int):
        _ = run_id, after_sequence, limit
        return (
            RunStartedEvent(
                event_id=UUID(int=11_003),
                run_id=RUN_ID,
                sequence=2,
                created_at=NOW,
                payload=EmptyPayload(),
            ),
        )

    async def list_artifacts(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        _ = run_id
        return ()

    async def read_artifact(
        self,
        run_id: UUID,
        artifact_id: UUID,
    ) -> tuple[ArtifactRef, bytes]:
        raise AssertionError((run_id, artifact_id))

    async def cancel(self, run_id: UUID, **kwargs: Any) -> RunOperationResult:
        self.cancel_args = {"run_id": run_id, **kwargs}
        return RunOperationResult(self.run, replayed=False)

    async def resume(self, run_id: UUID, **kwargs: Any) -> RunOperationResult:
        self.resume_args = {"run_id": run_id, **kwargs}
        return RunOperationResult(self.run, replayed=False)


def request_body() -> dict[str, Any]:
    return {
        "task": "fix the failing null check",
        "repository": {
            "kind": "FIXTURE",
            "fixture_id": "fixture-null-guard",
        },
        "base_commit": "abc123",
        "test_command": ["pytest", "-q"],
        "budget": {
            "max_steps": 4,
            "max_tool_calls": 4,
            "max_input_tokens": 10000,
            "max_output_tokens": 2000,
            "max_cost_usd": "1.00",
            "max_wall_time_seconds": 3600,
        },
    }


def test_create_requires_idempotency_key() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post("/api/v1/agent/runs", json=request_body())

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_MISSING"


def test_create_maps_repository_budget_and_provider_profile() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post("/api/v1/agent/runs", json=request_body(), headers=HEADERS)

    assert response.status_code == 201
    assert response.json()["id"] == str(RUN_ID)
    assert fake.command is not None
    assert fake.command.repository.fixture_id == "fixture-null-guard"
    assert fake.command.budget.no_progress_limit == 3
    assert fake.command.provider_profile == "mock"


def test_get_run_and_events_use_public_projection() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        run_response = client.get(f"/api/v1/agent/runs/{RUN_ID}")
        event_response = client.get(f"/api/v1/agent/runs/{RUN_ID}/events?limit=10")

    assert run_response.status_code == 200
    assert run_response.json()["status"] == "COMPLETED"
    assert "workspace_id" not in run_response.json()
    assert event_response.status_code == 200
    assert event_response.json()[0]["payload"] == {}


def test_cancel_and_resume_require_expected_version() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        cancel = client.post(
            f"/api/v1/agent/runs/{RUN_ID}/cancel",
            json={"reason": "user_requested"},
            headers=HEADERS,
        )
        resume = client.post(
            f"/api/v1/agent/runs/{RUN_ID}/resume",
            json={},
            headers={"Idempotency-Key": "resume-key-00001"},
        )

    assert cancel.status_code == 422
    assert resume.status_code == 422


def test_unknown_provider_profile_is_rejected_before_service_call() -> None:
    fake = FakeRunService()
    body = request_body()
    body["provider_profile"] = "missing-profile"

    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post("/api/v1/agent/runs", json=body, headers=HEADERS)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake.command is None
