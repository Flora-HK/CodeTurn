import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from typer.testing import CliRunner

import repairpilot.cli.main as cli
from repairpilot.application.runs import CreateRunCommand, RunOperationResult, RunService
from repairpilot.composition import ApplicationServices
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import ArtifactKind, WorkspaceKind, WorkspaceState
from repairpilot.domain.run import RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000001201")
ARTIFACT_ID = UUID("00000000-0000-4000-8000-000000001202")


def run():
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
            workspace_id=UUID("00000000-0000-4000-8000-000000001203"),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    )


def artifact() -> ArtifactRef:
    return ArtifactRef(
        artifact_id=ARTIFACT_ID,
        run_id=RUN_ID,
        kind=ArtifactKind.PATCH,
        media_type="text/x-diff",
        size_bytes=6,
        sha256="a" * 64,
        storage_ref=f"{ARTIFACT_ID}.bin",
        created_at=NOW,
    )


class FakeService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.run = run()

    async def create(self, command: CreateRunCommand, *, idempotency_key: str):
        self.calls.append(("create", (command, idempotency_key)))
        return RunOperationResult(self.run, replayed=False)

    async def get(self, run_id: UUID):
        self.calls.append(("get", run_id))
        return self.run

    async def list_events(self, run_id: UUID, *, after_sequence: int, limit: int):
        self.calls.append(("events", (run_id, after_sequence, limit)))
        return ()

    async def list_artifacts(self, run_id: UUID):
        self.calls.append(("artifacts", run_id))
        return (artifact(),)

    async def read_artifact(self, run_id: UUID, artifact_id: UUID):
        self.calls.append(("artifact", (run_id, artifact_id)))
        return artifact(), b"patch\n"

    async def cancel(self, run_id: UUID, **kwargs: Any):
        self.calls.append(("cancel", (run_id, kwargs)))
        return RunOperationResult(self.run, replayed=False)

    async def resume(self, run_id: UUID, **kwargs: Any):
        self.calls.append(("resume", (run_id, kwargs)))
        return RunOperationResult(self.run, replayed=False)


def services_for(fake: FakeService):
    async def dispose() -> None:
        return None

    @asynccontextmanager
    async def services(
        *args: object,
        **kwargs: object,
    ) -> AsyncGenerator[ApplicationServices]:
        _ = args, kwargs
        yield ApplicationServices(
            run_service=cast(RunService, fake),
            readiness_probe=lambda: asyncio.sleep(0, result=True),
            dispose=dispose,
        )

    return services


def test_run_command_uses_shared_application_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeService()
    monkeypatch.setattr(cli, "application_services", services_for(fake))

    result = CliRunner().invoke(
        cli.app,
        [
            "run",
            "--task",
            "fix",
            "--fixture-id",
            "fixture-null-guard",
            "--test-command",
            "pytest",
            "--test-command",
            "-q",
            "--idempotency-key",
            "create-key-00001",
        ],
    )

    assert result.exit_code == 0
    assert fake.calls[0][0] == "create"
    assert result.stdout.strip().startswith("{")


def test_status_events_and_artifact_commands(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    fake = FakeService()
    monkeypatch.setattr(cli, "application_services", services_for(fake))
    output = tmp_path / "patch.diff"
    runner = CliRunner()

    status = runner.invoke(cli.app, ["status", str(RUN_ID)])
    events = runner.invoke(cli.app, ["events", str(RUN_ID)])
    artifacts = runner.invoke(cli.app, ["artifacts", str(RUN_ID)])
    artifact_result = runner.invoke(
        cli.app,
        ["artifact", str(RUN_ID), str(ARTIFACT_ID), "--output", str(output)],
    )

    assert status.exit_code == 0
    assert json.loads(status.stdout)["id"] == str(RUN_ID)
    assert events.exit_code == 0
    assert artifacts.exit_code == 0
    assert artifact_result.exit_code == 0
    assert output.read_bytes() == b"patch\n"


def test_cancel_and_resume_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeService()
    monkeypatch.setattr(cli, "application_services", services_for(fake))
    runner = CliRunner()

    cancel = runner.invoke(
        cli.app,
        [
            "cancel",
            str(RUN_ID),
            "--expected-version",
            "1",
            "--idempotency-key",
            "cancel-key-00001",
        ],
    )
    resume = runner.invoke(
        cli.app,
        [
            "resume",
            str(RUN_ID),
            "--expected-version",
            "2",
            "--idempotency-key",
            "resume-key-00001",
        ],
    )

    assert cancel.exit_code == 0
    assert resume.exit_code == 0
    assert [call[0] for call in fake.calls[-2:]] == ["cancel", "resume"]
