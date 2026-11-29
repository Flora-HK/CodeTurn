import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.composition import create_api_app
from repairpilot.config.settings import Settings
from repairpilot.domain.actions import FinishAction, RequestApprovalAction, ToolCallAction
from repairpilot.domain.model import ModelResponse
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


def make_repo(path: Path) -> None:
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "RepairPilot Test")
    git(path, "config", "user.email", "repairpilot@example.invalid")
    (path / "calc.py").write_text(
        "def add(left: int, right: int) -> int:\n    return 4\n",
        encoding="utf-8",
    )
    (path / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add() -> None:\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    git(path, "add", "calc.py", "test_calc.py")
    git(path, "commit", "-m", "failing fixture")


def provider_factory() -> Callable[[str], ScriptedModelProvider]:
    patch = (
        "diff --git a/calc.py b/calc.py\n"
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def add(left: int, right: int) -> int:\n"
        "-    return 4\n"
        "+    return left + right\n"
    )

    def responses(_profile: str) -> ScriptedModelProvider:
        return ScriptedModelProvider(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "calc.py", "end_line": 2},
                        reason="inspect implementation",
                    )
                ),
                response(
                    ToolCallAction(
                        tool_name="apply_patch",
                        arguments={"unified_diff": patch},
                        reason="fix implementation",
                    )
                ),
                response(
                    ToolCallAction(
                        tool_name="run_tests",
                        arguments={},
                        reason="verify fix",
                    )
                ),
                response(FinishAction(summary="tests pass")),
            )
        )

    return responses


def response(action: FinishAction | RequestApprovalAction | ToolCallAction) -> ModelResponse:
    return ModelResponse(
        content=action.model_dump_json(),
        input_tokens=1,
        output_tokens=1,
    )


def settings_for(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )


def test_api_repair_loop_survives_workspace_cleanup(tmp_path: Path) -> None:
    source = tmp_path / "repo"
    make_repo(source)
    original = (source / "calc.py").read_text(encoding="utf-8")
    settings = settings_for(tmp_path)
    app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=provider_factory(),
    )

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/agent/runs",
            headers={"Idempotency-Key": "create-key-integration"},
            json={
                "task": "fix add",
                "repository": {"kind": "LOCAL_PATH", "path": "repo"},
                "test_command": ["python", "-m", "pytest", "-q"],
                "budget": {
                    "max_steps": 8,
                    "max_tool_calls": 8,
                    "max_input_tokens": 20_000,
                    "max_output_tokens": 4_000,
                    "max_cost_usd": "1.00",
                    "max_wall_time_seconds": 600,
                    "no_progress_limit": 3,
                },
            },
        )
        assert response.status_code == 201, response.text
        run = response.json()
        assert run["status"] == "COMPLETED"
        assert run["workspace_state"] == "DESTROYED"
        assert run["outcome"]["patch_artifact_id"] is not None
        artifact_list = client.get(f"/api/v1/agent/runs/{run['id']}/artifacts")
        assert artifact_list.status_code == 200
        assert artifact_list.json()
        artifact_id = run["outcome"]["patch_artifact_id"]
        downloaded = client.get(f"/api/v1/agent/runs/{run['id']}/artifacts/{artifact_id}")
        assert downloaded.status_code == 200
        assert b"return left + right" in downloaded.content

        listed = client.get("/api/v1/agent/runs?status=COMPLETED&limit=20")
        assert listed.status_code == 200
        assert any(item["id"] == run["id"] for item in listed.json()["items"])

    assert (source / "calc.py").read_text(encoding="utf-8") == original


def test_async_start_streams_events_and_replays_same_run(tmp_path: Path) -> None:
    source = tmp_path / "repo"
    make_repo(source)
    settings = settings_for(tmp_path)
    provider_calls: list[str] = []

    def factory(profile: str) -> ScriptedModelProvider:
        provider_calls.append(profile)
        return provider_factory()(profile)

    app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=factory,
    )
    idempotency_key = "start-key-integration-0001"
    body = {
        "task": "fix add",
        "repository": {"kind": "LOCAL_PATH", "path": "repo"},
        "test_command": ["python", "-m", "pytest", "-q"],
        "budget": {
            "max_steps": 8,
            "max_tool_calls": 8,
            "max_input_tokens": 20_000,
            "max_output_tokens": 4_000,
            "max_cost_usd": "1.00",
            "max_wall_time_seconds": 600,
            "no_progress_limit": 3,
        },
    }

    with TestClient(app, raise_server_exceptions=False) as client:
        started = client.post(
            "/api/v1/agent/runs/start",
            headers={"Idempotency-Key": idempotency_key},
            json=body,
        )
        assert started.status_code == 202, started.text
        run_id = started.json()["id"]

        streamed = client.get(f"/api/v1/agent/runs/{run_id}/events/stream?after_sequence=0")
        assert streamed.status_code == 200, streamed.text
        events = [
            json.loads(line.removeprefix("data: "))
            for line in streamed.text.splitlines()
            if line.startswith("data: ")
        ]
        sequences = [event["sequence"] for event in events]
        assert sequences == sorted(set(sequences))
        assert events[0]["type"] == "RUN_CREATED"
        assert events[-1]["type"] == "RUN_COMPLETED"

        completed = client.get(f"/api/v1/agent/runs/{run_id}")
        assert completed.status_code == 200
        assert completed.json()["status"] == "COMPLETED"

        replay = client.post(
            "/api/v1/agent/runs/start",
            headers={"Idempotency-Key": idempotency_key},
            json=body,
        )
        assert replay.status_code == 202
        assert replay.json()["id"] == run_id
        assert replay.json()["status"] == "COMPLETED"
        assert len(provider_calls) == 1


def test_approval_resumes_after_api_restart_and_executes_once(tmp_path: Path) -> None:
    source = tmp_path / "repo"
    make_repo(source)
    original = (source / "calc.py").read_text(encoding="utf-8")
    settings = settings_for(tmp_path)
    patch = (
        "diff --git a/calc.py b/calc.py\n"
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def add(left: int, right: int) -> int:\n"
        "-    return 4\n"
        "+    return left + right\n"
    )
    first_app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=lambda profile: ScriptedModelProvider(
            (
                response(
                    RequestApprovalAction(
                        tool_name="apply_patch",
                        arguments={"unified_diff": patch},
                        reason="apply reviewed patch",
                    )
                ),
            )
        ),
    )
    start_body = {
        "task": "fix add",
        "repository": {"kind": "LOCAL_PATH", "path": "repo"},
        "test_command": ["python", "-m", "pytest", "-q"],
        "budget": {
            "max_steps": 8,
            "max_tool_calls": 8,
            "max_input_tokens": 20_000,
            "max_output_tokens": 4_000,
            "max_cost_usd": "1.00",
            "max_wall_time_seconds": 600,
            "no_progress_limit": 3,
        },
    }

    with TestClient(first_app, raise_server_exceptions=False) as client:
        started = client.post(
            "/api/v1/agent/runs/start",
            headers={"Idempotency-Key": "start-key-approval-0001"},
            json=start_body,
        )
        assert started.status_code == 202, started.text
        run_id = started.json()["id"]
        deadline = time.monotonic() + 30
        waiting = started.json()
        while waiting["status"] != "WAITING_APPROVAL" and time.monotonic() < deadline:
            time.sleep(0.1)
            current = client.get(f"/api/v1/agent/runs/{run_id}")
            assert current.status_code == 200
            waiting = current.json()
        assert waiting["status"] == "WAITING_APPROVAL", waiting
        pending = waiting["pending_approval"]
        assert pending["tool_name"] == "apply_patch"
        assert pending["arguments_preview"] == {
            "changed_paths": ["calc.py"],
            "patch_bytes": len(patch.encode("utf-8")),
            "paths_truncated": False,
        }

    second_app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=lambda profile: ScriptedModelProvider(
            (
                response(
                    ToolCallAction(
                        tool_name="run_tests",
                        arguments={},
                        reason="verify approved patch",
                    )
                ),
                response(FinishAction(summary="tests pass")),
            )
        ),
    )
    with TestClient(second_app, raise_server_exceptions=False) as client:
        approved = client.post(
            f"/api/v1/agent/runs/{run_id}/approval",
            headers={"Idempotency-Key": "approval-key-integration-0001"},
            json={
                "approval_request_id": pending["approval_request_id"],
                "decision": "APPROVE",
                "expected_run_version": waiting["version"],
                "reason": "operator approved",
            },
        )
        assert approved.status_code == 202, approved.text

        streamed = client.get(f"/api/v1/agent/runs/{run_id}/events/stream?after_sequence=0")
        events = [
            json.loads(line.removeprefix("data: "))
            for line in streamed.text.splitlines()
            if line.startswith("data: ")
        ]
        assert any(event["type"] == "APPROVAL_GRANTED" for event in events)
        assert (
            sum(
                event["type"] == "TOOL_STARTED" and event["payload"]["tool_name"] == "apply_patch"
                for event in events
            )
            == 1
        )
        assert events[-1]["type"] == "RUN_COMPLETED"

        completed = client.get(f"/api/v1/agent/runs/{run_id}")
        assert completed.status_code == 200
        assert completed.json()["status"] == "COMPLETED"
        assert completed.json()["outcome"]["patch_artifact_id"] is not None

    assert (source / "calc.py").read_text(encoding="utf-8") == original


def test_ready_does_not_expose_database_failure(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:secret@127.0.0.1:1/test",
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=provider_factory(),
    )

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert "postgresql" not in response.text
    assert "secret" not in response.text
