import asyncio
import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelResponse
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
    git(repo, "commit", "-m", "failing value")


def action(action_type: str, **values) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {"schema_version": "codeturn-v1", "type": action_type, **values},
            ensure_ascii=False,
        ),
        input_tokens=2,
        output_tokens=2,
    )


def test_approval_patch_docker_tests_and_workspace_commit(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    make_repo(sources)
    source_file = sources / "demo" / "value.py"
    original = source_file.read_bytes()
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
    )
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=sources,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    provider = ScriptedModelProvider(
        (
            action(
                "CALL_TOOL",
                tool_name="apply_patch",
                arguments={"unified_diff": patch},
                reason="Fix value",
            ),
            action(
                "CALL_TOOL",
                tool_name="run_tests",
                arguments={},
                reason="Verify value",
            ),
            action("RESPOND", content="Value is fixed and tests pass."),
        )
    )
    app = create_api_app(settings, provider=provider)

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-approval-api-0001"},
            json={
                "mode": "PROJECT",
                "title": "Fix value",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        )
        assert created.status_code == 201, created.text
        session = created.json()
        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-approval-api-0001"},
            json={
                "content": "Fix the failing test",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text

        waiting = wait_for_status(client, session["id"], "WAITING_APPROVAL")
        first_pending = waiting["latest_turn"]["pending_approval"]
        assert first_pending["tool_name"] == "apply_patch"
        assert "unified_diff" not in first_pending["arguments_preview"]
        assert checkpoint_count() == 1

        approved_patch = client.post(
            f"/api/v1/sessions/{session['id']}/approvals/{first_pending['approval_id']}",
            headers={"Idempotency-Key": "approve-patch-api-0001"},
            json={
                "decision": "APPROVE",
                "expected_turn_version": waiting["latest_turn"]["version"],
                "reason": "safe patch",
            },
        )
        assert approved_patch.status_code == 202, approved_patch.text

        waiting_tests = wait_for_new_pending(
            client,
            session["id"],
            previous_approval_id=first_pending["approval_id"],
        )
        second_pending = waiting_tests["latest_turn"]["pending_approval"]
        assert second_pending["tool_name"] == "run_tests"
        approved_tests = client.post(
            f"/api/v1/sessions/{session['id']}/approvals/{second_pending['approval_id']}",
            headers={"Idempotency-Key": "approve-tests-api-0001"},
            json={
                "decision": "APPROVE",
                "expected_turn_version": waiting_tests["latest_turn"]["version"],
                "reason": "run tests",
            },
        )
        assert approved_tests.status_code == 202, approved_tests.text

        completed = wait_for_status(
            client,
            session["id"],
            "COMPLETED",
            timeout=90,
            require_result_commit=True,
        )
        assert completed["latest_turn"]["result_commit"]
        assert completed["messages"][-1]["content"] == "Value is fixed and tests pass."
        events = client.get(f"/api/v1/sessions/{session['id']}/events").json()
        tool_starts = [
            event["payload"].get("tool_name")
            for event in events
            if event["type"] == "TOOL_STARTED"
        ]
        assert tool_starts == ["apply_patch", "run_tests"]
        assert all(
            "arguments" not in event["payload"]
            for event in events
            if event["type"] == "DECISION_RECORDED"
        )
        artifacts = client.get(f"/api/v1/sessions/{session['id']}/artifacts").json()
        kinds = {artifact["kind"] for artifact in artifacts}
        assert {"PATCH", "TEST_LOG"} <= kinds

    assert source_file.read_bytes() == original


def test_cancel_waiting_approval_through_api(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    make_repo(sources)
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-VALUE = 1\n"
        "+VALUE = 2\n"
    )
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=sources,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_api_app(
        settings,
        provider=ScriptedModelProvider(
            (
                action(
                    "CALL_TOOL",
                    tool_name="apply_patch",
                    arguments={"unified_diff": patch},
                    reason="Fix value",
                ),
            )
        ),
    )

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-cancel-api-0001"},
            json={
                "mode": "PROJECT",
                "title": "Cancel patch",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        ).json()
        client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-cancel-api-0001"},
            json={
                "content": "Patch but wait",
                "expected_session_version": created["version"],
            },
        )
        waiting = wait_for_status(client, created["id"], "WAITING_APPROVAL")
        turn = waiting["latest_turn"]
        cancelled = client.post(
            f"/api/v1/sessions/{created['id']}/turns/{turn['id']}/cancel",
            headers={"Idempotency-Key": "cancel-approval-api-0001"},
            json={
                "expected_turn_version": turn["version"],
                "reason": "operator stopped",
            },
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"
        assert cancelled.json()["pending_approval"] is None


def wait_for_status(
    client: TestClient,
    session_id: str,
    status: str,
    *,
    timeout: float = 20,
    require_result_commit: bool = False,
) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sessions/{session_id}")
        assert response.status_code == 200, response.text
        latest = response.json()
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
    *,
    previous_approval_id: str,
    timeout: float = 20,
) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sessions/{session_id}")
        assert response.status_code == 200, response.text
        latest = response.json()
        turn = latest["latest_turn"]
        pending = turn["pending_approval"] if turn else None
        if (
            turn
            and turn["status"] == "WAITING_APPROVAL"
            and pending
            and pending["approval_id"] != previous_approval_id
        ):
            return latest
        if turn and turn["status"] == "FAILED":
            raise AssertionError(f"turn failed: {latest}")
        time.sleep(0.05)
    raise AssertionError(f"new approval did not appear: {latest}")


def checkpoint_count() -> int:
    async def query() -> int:
        engine = create_async_engine(DATABASE_URL)
        try:
            async with engine.connect() as connection:
                value = await connection.scalar(
                    text("SELECT COUNT(*) FROM agent_checkpoints")
                )
                return int(value or 0)
        finally:
            await engine.dispose()

    return asyncio.run(query())
