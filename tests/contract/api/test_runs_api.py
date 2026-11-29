from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from fastapi import FastAPI

from repairpilot.application.errors import ApprovalNotPending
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
from repairpilot.domain.run import ApprovalRequest, RunOutcome, RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.ports.run_store import RunCursor, RunPage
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


def waiting_run():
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
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    ).model_copy(
        update={
            "status": RunStatus.WAITING_APPROVAL,
            "pending_approval": ApprovalRequest(
                request_id=UUID(int=11_010),
                tool_call_id=UUID(int=11_011),
                tool_name="apply_patch",
                arguments_digest="5" * 64,
                arguments_preview={
                    "changed_paths": ["calc.py"],
                    "patch_bytes": 120,
                },
                reason="apply patch",
                requested_at=NOW,
            ),
        }
    )


@dataclass
class FakeRunService:
    run: Any = None
    command: CreateRunCommand | None = None
    start_command: CreateRunCommand | None = None
    event_queries: list[tuple[int, int]] = field(default_factory=lambda: list[tuple[int, int]]())
    cancel_args: dict[str, Any] | None = None
    approval_args: dict[str, Any] | None = None
    resume_args: dict[str, Any] | None = None
    list_args: dict[str, Any] | None = None
    list_page: RunPage | None = None
    events: tuple[RunStartedEvent, ...] = field(
        default_factory=lambda: (
            RunStartedEvent(
                event_id=UUID(int=11_003),
                run_id=RUN_ID,
                sequence=2,
                created_at=NOW,
                payload=EmptyPayload(),
            ),
        )
    )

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

    async def start(
        self,
        command: CreateRunCommand,
        *,
        idempotency_key: str,
    ) -> RunOperationResult:
        _ = idempotency_key
        self.start_command = command
        running = self.run.model_copy(update={"status": RunStatus.RUNNING})
        return RunOperationResult(running, replayed=False)

    async def get(self, run_id: UUID):
        _ = run_id
        return self.run

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage:
        self.list_args = {
            "status": status,
            "limit": limit,
            "cursor": cursor,
        }
        return self.list_page or RunPage(items=(self.run,), next_cursor=None)

    async def list_events(self, run_id: UUID, *, after_sequence: int, limit: int):
        _ = run_id
        self.event_queries.append((after_sequence, limit))
        return tuple(event for event in self.events if event.sequence > after_sequence)[:limit]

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

    async def decide_approval(self, run_id: UUID, **kwargs: Any) -> RunOperationResult:
        self.approval_args = {"run_id": run_id, **kwargs}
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


def test_start_returns_202_and_maps_create_request() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post(
            "/api/v1/agent/runs/start",
            json=request_body(),
            headers={"Idempotency-Key": "start-key-00001"},
        )

    assert response.status_code == 202
    assert response.json()["id"] == str(RUN_ID)
    assert response.json()["status"] == "RUNNING"
    assert fake.start_command is not None
    assert fake.start_command.repository.fixture_id == "fixture-null-guard"
    assert fake.start_command.test_command == ("pytest", "-q")


def test_start_requires_idempotency_key() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post("/api/v1/agent/runs/start", json=request_body())

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_MISSING"


def test_start_openapi_declares_run_response_schema() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)
    operation = app.openapi()["paths"]["/api/v1/agent/runs/start"]["post"]

    response_schema = operation["responses"]["202"]["content"]["application/json"]["schema"]
    assert response_schema == {"$ref": "#/components/schemas/RunResponse"}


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


def test_list_runs_filters_and_returns_opaque_next_cursor() -> None:
    fake = FakeRunService()
    next_cursor = RunCursor(updated_at=NOW, run_id=UUID(int=11_020))
    fake.list_page = RunPage(items=(fake.run,), next_cursor=next_cursor)

    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.get("/api/v1/agent/runs?status=COMPLETED&limit=10")

    assert response.status_code == 200
    assert response.json()["items"][0]["id"] == str(RUN_ID)
    assert isinstance(response.json()["next_cursor"], str)
    assert fake.list_args == {
        "status": RunStatus.COMPLETED,
        "limit": 10,
        "cursor": None,
    }


def test_list_runs_decodes_cursor_before_service_call() -> None:
    fake = FakeRunService()
    next_cursor = RunCursor(updated_at=NOW, run_id=UUID(int=11_020))
    fake.list_page = RunPage(items=(fake.run,), next_cursor=next_cursor)

    with client_for(run_service=cast(RunService, fake)) as client:
        first = client.get("/api/v1/agent/runs?limit=10")
        cursor = first.json()["next_cursor"]
        second = client.get(f"/api/v1/agent/runs?limit=10&cursor={cursor}")

    assert second.status_code == 200
    assert fake.list_args is not None
    assert fake.list_args["cursor"] == next_cursor


def test_list_runs_rejects_invalid_cursor() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.get("/api/v1/agent/runs?cursor=not-a-valid-cursor")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_CURSOR"


def test_waiting_run_exposes_bounded_pending_approval() -> None:
    fake = FakeRunService(run=waiting_run())
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.get(f"/api/v1/agent/runs/{RUN_ID}")

    pending = response.json()["pending_approval"]
    assert response.status_code == 200
    assert pending["approval_request_id"] == str(UUID(int=11_010))
    assert pending["tool_name"] == "apply_patch"
    assert pending["arguments_preview"] == {
        "changed_paths": ["calc.py"],
        "patch_bytes": 120,
    }


def test_event_stream_replays_from_sequence_and_closes_after_terminal() -> None:
    fake = FakeRunService()
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.get(
            f"/api/v1/agent/runs/{RUN_ID}/events/stream?after_sequence=1",
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "id: 2\n" in response.text
    assert "event: RUN_STARTED\n" in response.text
    assert '"sequence":2' in response.text
    assert fake.event_queries[0] == (1, 100)


def test_stream_openapi_declares_event_stream_content() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)
    operation = app.openapi()["paths"]["/api/v1/agent/runs/{run_id}/events/stream"]["get"]

    assert "text/event-stream" in operation["responses"]["200"]["content"]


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


def test_approval_returns_202_and_maps_decision() -> None:
    fake = FakeRunService(run=waiting_run())
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post(
            f"/api/v1/agent/runs/{RUN_ID}/approval",
            json={
                "approval_request_id": str(UUID(int=11_010)),
                "decision": "APPROVE",
                "expected_run_version": 1,
                "reason": "operator approved",
            },
            headers={"Idempotency-Key": "approval-key-0001"},
        )

    assert response.status_code == 202
    assert fake.approval_args is not None
    assert fake.approval_args["approval_request_id"] == UUID(int=11_010)
    assert fake.approval_args["decision"].value == "APPROVE"
    assert fake.approval_args["expected_version"] == 1
    assert fake.approval_args["reason"] == "operator approved"


def test_approval_requires_idempotency_key() -> None:
    fake = FakeRunService(run=waiting_run())
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post(
            f"/api/v1/agent/runs/{RUN_ID}/approval",
            json={
                "approval_request_id": str(UUID(int=11_010)),
                "decision": "DENY",
                "expected_run_version": 1,
                "reason": "operator denied",
            },
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_MISSING"


def test_approval_not_pending_maps_to_conflict() -> None:
    fake = FakeRunService(run=waiting_run())

    async def reject(run_id: UUID, **kwargs: Any) -> RunOperationResult:
        _ = run_id, kwargs
        raise ApprovalNotPending("approval request is not pending")

    fake.decide_approval = reject  # type: ignore[method-assign]
    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post(
            f"/api/v1/agent/runs/{RUN_ID}/approval",
            json={
                "approval_request_id": str(UUID(int=11_010)),
                "decision": "APPROVE",
                "expected_run_version": 1,
                "reason": "operator approved",
            },
            headers={"Idempotency-Key": "approval-key-conflict"},
        )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "APPROVAL_NOT_PENDING"


def test_approval_openapi_uses_run_response() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)
    operation = app.openapi()["paths"]["/api/v1/agent/runs/{run_id}/approval"]["post"]

    response_schema = operation["responses"]["202"]["content"]["application/json"]["schema"]
    assert response_schema == {"$ref": "#/components/schemas/RunResponse"}


def test_unknown_provider_profile_is_rejected_before_service_call() -> None:
    fake = FakeRunService()
    body = request_body()
    body["provider_profile"] = "missing-profile"

    with client_for(run_service=cast(RunService, fake)) as client:
        response = client.post("/api/v1/agent/runs", json=body, headers=HEADERS)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake.command is None
