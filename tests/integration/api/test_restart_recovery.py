import asyncio
import json
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelRequest, ModelResponse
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


def make_repo(root: Path) -> None:
    repo = root / "demo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "CodeTurn Test")
    git(repo, "config", "user.email", "codeturn@example.invalid")
    (repo / "value.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "test_value.py").write_text(
        "from value import VALUE\n\ndef test_value() -> None:\n    assert VALUE == 2\n",
        encoding="utf-8",
    )
    git(repo, "add", "value.py", "test_value.py")
    git(repo, "commit", "-m", "initial")


def response(payload: dict) -> ModelResponse:
    return ModelResponse(
        content=json.dumps({"schema_version": "codeturn-v1", **payload}),
        input_tokens=2,
        output_tokens=2,
    )


def settings_for(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path / "sources",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )


def test_waiting_approval_survives_api_restart_and_executes_once(
    tmp_path: Path,
) -> None:
    (tmp_path / "sources").mkdir()
    make_repo(tmp_path / "sources")
    settings = settings_for(tmp_path)
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
    )
    first_app = create_api_app(
        settings,
        provider=ScriptedModelProvider(
            (
                response(
                    {
                        "type": "CALL_TOOL",
                        "tool_name": "apply_patch",
                        "arguments": {"unified_diff": patch},
                        "reason": "Fix value",
                    }
                ),
            )
        ),
    )

    with TestClient(first_app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-restart-approval-0001"},
            json={
                "mode": "PROJECT",
                "title": "Restart approval",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        ).json()
        client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-restart-approval-0001"},
            json={
                "content": "Fix it after restart",
                "expected_session_version": created["version"],
            },
        )
        waiting = wait_for_status(client, created["id"], "WAITING_APPROVAL")
        pending = waiting["latest_turn"]["pending_approval"]
        turn_id = waiting["latest_turn"]["id"]

    second_app = create_api_app(
        settings,
        provider=ScriptedModelProvider(
            (
                response(
                    {
                        "type": "CALL_TOOL",
                        "tool_name": "run_tests",
                        "arguments": {},
                        "reason": "Verify after restart",
                    }
                ),
                response(
                    {
                        "type": "RESPOND",
                        "content": "Restart recovery passed.",
                    }
                ),
            )
        ),
    )
    with TestClient(second_app, raise_server_exceptions=False) as client:
        approved = client.post(
            f"/api/v1/sessions/{created['id']}/approvals/{pending['approval_id']}",
            headers={"Idempotency-Key": "approve-after-restart-0001"},
            json={
                "decision": "APPROVE",
                "expected_turn_version": waiting["latest_turn"]["version"],
                "reason": "approved after restart",
            },
        )
        assert approved.status_code == 202, approved.text
        tests_waiting = wait_for_new_pending(
            client,
            created["id"],
            pending["approval_id"],
        )
        tests_pending = tests_waiting["latest_turn"]["pending_approval"]
        client.post(
            f"/api/v1/sessions/{created['id']}/approvals/{tests_pending['approval_id']}",
            headers={"Idempotency-Key": "approve-tests-after-restart-0001"},
            json={
                "decision": "APPROVE",
                "expected_turn_version": tests_waiting["latest_turn"]["version"],
                "reason": "run tests",
            },
        )
        completed = wait_for_status(
            client,
            created["id"],
            "COMPLETED",
            timeout=90,
            require_result_commit=True,
        )
        events = client.get(f"/api/v1/sessions/{created['id']}/events").json()
        assert (
            sum(
                event["type"] == "TOOL_STARTED"
                and event["payload"].get("tool_name") == "apply_patch"
                for event in events
            )
            == 1
        )
        assert completed["latest_turn"]["result_commit"]
        assert events[-1]["turn_id"] == turn_id or events[-1]["type"] == "CHECKPOINT_SAVED"


class BlockingProvider:
    name = "blocking"
    model = "blocking-model"

    def __init__(self) -> None:
        self.started = threading.Event()

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


def test_interrupted_model_step_retries_same_step_without_reexecution(
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    blocking = BlockingProvider()
    first_app = create_api_app(settings, provider=blocking)
    with TestClient(first_app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-interrupted-session-0001"},
            json={"mode": "CHAT", "title": "Interrupted"},
        ).json()
        client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-interrupted-message-0001"},
            json={
                "content": "This model call will be interrupted",
                "expected_session_version": created["version"],
            },
        )
        assert blocking.started.wait(timeout=5)
        running = client.get(f"/api/v1/sessions/{created['id']}").json()
        assert running["latest_turn"]["status"] == "RUNNING"
        first_events = client.get(
            f"/api/v1/sessions/{created['id']}/events"
        ).json()
        requested = next(
            event for event in first_events if event["type"] == "MODEL_REQUESTED"
        )
        assert requested["step_id"]

    second_app = create_api_app(
        settings,
        provider=ScriptedModelProvider(
            (
                response(
                    {
                        "type": "RESPOND",
                        "content": "Recovered model request.",
                    }
                ),
            )
        ),
    )
    with TestClient(second_app, raise_server_exceptions=False) as client:
        deadline = time.monotonic() + 10
        latest: dict = {}
        while time.monotonic() < deadline:
            latest = client.get(f"/api/v1/sessions/{created['id']}").json()
            if latest["latest_turn"]["status"] == "COMPLETED":
                break
            time.sleep(0.05)
        assert latest["latest_turn"]["status"] == "COMPLETED"
        events = client.get(f"/api/v1/sessions/{created['id']}/events").json()
        resumed = next(event for event in events if event["type"] == "TURN_RESUMED")
        assert resumed["step_id"] == requested["step_id"]
        assert resumed["payload"]["classification"] == "RETRY_MODEL_STEP"
        assert sum(event["type"] == "MODEL_REQUESTED" for event in events) == 1
        assert any(event["type"] == "ASSISTANT_MESSAGE_RECORDED" for event in events)


def test_waiting_turn_can_be_cancelled_after_api_restart(tmp_path: Path) -> None:
    (tmp_path / "sources").mkdir()
    make_repo(tmp_path / "sources")
    settings = settings_for(tmp_path)
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
    )
    first_app = create_api_app(
        settings,
        provider=ScriptedModelProvider(
            (
                response(
                    {
                        "type": "CALL_TOOL",
                        "tool_name": "apply_patch",
                        "arguments": {"unified_diff": patch},
                        "reason": "Fix value",
                    }
                ),
            )
        ),
    )
    with TestClient(first_app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-restart-cancel-0001"},
            json={
                "mode": "PROJECT",
                "title": "Restart cancel",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        ).json()
        client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-restart-cancel-0001"},
            json={
                "content": "Wait for approval",
                "expected_session_version": created["version"],
            },
        )
        waiting = wait_for_status(client, created["id"], "WAITING_APPROVAL")
        turn = waiting["latest_turn"]

    second_app = create_api_app(settings)
    with TestClient(second_app, raise_server_exceptions=False) as client:
        cancelled = client.post(
            f"/api/v1/sessions/{created['id']}/turns/{turn['id']}/cancel",
            headers={"Idempotency-Key": "cancel-after-restart-0001"},
            json={
                "expected_turn_version": turn["version"],
                "reason": "cancel after restart",
            },
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"


def wait_for_status(
    client: TestClient,
    session_id: str,
    status: str,
    *,
    timeout: float = 30,
    require_result_commit: bool = False,
) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        latest = client.get(f"/api/v1/sessions/{session_id}").json()
        turn = latest["latest_turn"]
        if (
            turn
            and turn["status"] == status
            and (not require_result_commit or turn["result_commit"])
        ):
            return latest
        if turn and turn["status"] == "FAILED":
            raise AssertionError(f"turn failed: {latest}")
        time.sleep(0.05)
    raise AssertionError(f"turn did not reach {status}: {latest}")


def wait_for_new_pending(
    client: TestClient,
    session_id: str,
    previous_approval_id: str,
) -> dict:
    deadline = time.monotonic() + 30
    latest: dict = {}
    while time.monotonic() < deadline:
        latest = client.get(f"/api/v1/sessions/{session_id}").json()
        turn = latest["latest_turn"]
        pending = turn["pending_approval"] if turn else None
        if (
            pending
            and pending["approval_id"] != previous_approval_id
            and turn["status"] == "WAITING_APPROVAL"
        ):
            return latest
        if turn and turn["status"] == "FAILED":
            raise AssertionError(f"turn failed: {latest}")
        time.sleep(0.05)
    raise AssertionError(f"new approval did not appear: {latest}")
