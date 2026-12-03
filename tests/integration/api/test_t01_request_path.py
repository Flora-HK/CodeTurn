import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelResponse
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def make_repo(root: Path) -> None:
    repo = root / "demo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "CodeTurn Test")
    git(repo, "config", "user.email", "codeturn@example.invalid")
    (repo / "service.py").write_text(
        "def service_name() -> str:\n    return 'billing'\n",
        encoding="utf-8",
    )
    git(repo, "add", "service.py")
    git(repo, "commit", "-m", "initial")


def action(action_type: str, **values: object) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {"schema_version": "codeturn-v1", "type": action_type, **values},
            ensure_ascii=False,
        ),
        input_tokens=4,
        output_tokens=3,
    )


def test_api_session_turn_tool_loop_reaches_sse_completion(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    make_repo(sources)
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
                tool_name="list_files",
                arguments={"path": ".", "recursive": True},
                reason="Inspect repository",
            ),
            action(
                "CALL_TOOL",
                tool_name="read_file",
                arguments={"path": "service.py"},
                reason="Read service module",
            ),
            action("RESPOND", content="service.py defines billing."),
        )
    )
    app = create_api_app(settings, provider=provider)

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "t01-create-session-0001"},
            json={
                "mode": "PROJECT",
                "title": "T01 request path",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        )
        assert created.status_code == 201, created.text
        session = created.json()
        assert session["workspace_state"] == "READY"

        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "t01-send-message-0001"},
            json={
                "content": "Identify the service module.",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text
        queued_turn = sent.json()["turn"]
        assert queued_turn["status"] in {"QUEUED", "RUNNING", "COMPLETED"}

        streamed: list[dict] = []
        with client.stream(
            "GET",
            f"/api/v1/sessions/{session['id']}/events/stream?after_sequence=0",
        ) as response:
            assert response.status_code == 200, response.text
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                event = json.loads(line.removeprefix("data: "))
                streamed.append(event)
                if event["type"] == "TURN_COMPLETED":
                    break

        event_types = [event["type"] for event in streamed]
        assert event_types.count("MODEL_REQUESTED") == 3
        assert event_types.count("TOOL_STARTED") == 2
        assert event_types.count("TOOL_FINISHED") == 2
        assert event_types.count("OBSERVATION_RECORDED") == 2
        assert "TURN_STARTED" in event_types
        assert "TURN_COMPLETED" in event_types
        assert [
            event["payload"].get("tool_name")
            for event in streamed
            if event["type"] == "TOOL_STARTED"
        ] == ["list_files", "read_file"]
        assert [event["sequence"] for event in streamed] == list(range(1, len(streamed) + 1))
        assert {event["session_id"] for event in streamed} == {session["id"]}
        assert {event["turn_id"] for event in streamed if event["turn_id"]} == {
            queued_turn["id"]
        }

        detail = wait_for_completed(client, session["id"])
        assert detail["latest_turn"]["status"] == "COMPLETED"
        assert detail["messages"][-1]["content"] == "service.py defines billing."


def wait_for_completed(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 5
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sessions/{session_id}")
        assert response.status_code == 200, response.text
        latest = response.json()
        turn = latest["latest_turn"]
        if turn and turn["status"] == "COMPLETED":
            return latest
        time.sleep(0.02)
    raise AssertionError(f"turn did not complete: {latest}")
