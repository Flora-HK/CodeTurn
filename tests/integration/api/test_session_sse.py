import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def test_session_sse_resumes_after_sequence_and_survives_turn_completion(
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
    app = create_api_app(settings, provider=DemoModelProvider())
    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-sse-session-0001"},
            json={"mode": "CHAT", "title": "SSE resume"},
        ).json()
        client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-sse-message-0001"},
            json={
                "content": "first",
                "expected_session_version": created["version"],
            },
        )
        detail = wait_for_completed(client, created["id"])
        after = detail["last_event_sequence"] - 3

        events: list[dict] = []
        with client.stream(
            "GET",
            f"/api/v1/sessions/{created['id']}/events/stream?after_sequence={after}",
        ) as response:
            assert response.status_code == 200
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                event = json.loads(line.removeprefix("data: "))
                events.append(event)
                if event["type"] == "TURN_COMPLETED":
                    break

        sequences = [event["sequence"] for event in events]
        assert sequences == sorted(set(sequences))
        assert sequences[0] > after
        assert any(event["type"] == "TURN_COMPLETED" for event in events)


def wait_for_completed(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 5
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sessions/{session_id}")
        assert response.status_code == 200
        latest = response.json()
        turn = latest["latest_turn"]
        if turn and turn["status"] == "COMPLETED":
            return latest
        time.sleep(0.02)
    raise AssertionError(f"turn did not complete: {latest}")
