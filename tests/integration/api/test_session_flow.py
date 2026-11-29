import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def test_session_api_persists_chat_across_turns(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_api_app(settings, provider=DemoModelProvider())

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-session-integration-0001"},
            json={"mode": "CHAT", "title": "Integration chat"},
        )
        assert created.status_code == 201, created.text
        session = created.json()

        first = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-session-integration-0001"},
            json={
                "content": "First turn",
                "expected_session_version": session["version"],
            },
        )
        assert first.status_code == 202, first.text
        detail = wait_for_completed_turn(client, session["id"])

        second = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-session-integration-0002"},
            json={
                "content": "Second turn",
                "expected_session_version": detail["version"],
            },
        )
        assert second.status_code == 202, second.text
        detail = wait_for_completed_turn(client, session["id"])

        assert len(detail["messages"]) == 4
        events = client.get(f"/api/v1/sessions/{session['id']}/events").json()
        assert [event["sequence"] for event in events] == list(
            range(1, len(events) + 1)
        )
        assert sum(event["type"] == "TURN_COMPLETED" for event in events) == 2


def wait_for_completed_turn(client: TestClient, session_id: str) -> dict:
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
