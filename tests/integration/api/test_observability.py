import time
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelRequest, ModelResponse
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration

TRACE_ID = UUID("33333333-3333-4333-8333-333333333333")


class FailingProvider:
    name = "failing"
    model = "failing-v1"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        raise RuntimeError("simulated provider outage")


def test_failure_is_locatable_from_metrics_to_one_trace(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    app = create_api_app(settings, provider=FailingProvider())

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={
                "Idempotency-Key": "create-observability-0001",
                "X-Trace-ID": str(TRACE_ID),
            },
            json={"mode": "CHAT", "title": "Fault trace"},
        )
        assert created.status_code == 201, created.text
        session = created.json()

        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={
                "Idempotency-Key": "send-observability-0001",
                "X-Trace-ID": str(TRACE_ID),
            },
            json={
                "content": "Trigger a provider failure",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text
        wait_for_failed_turn(client, session["id"])

        metrics = client.get(
            "/api/v1/observability/metrics",
            headers={"X-Trace-ID": str(UUID(int=90))},
        )
        assert metrics.status_code == 200, metrics.text
        body = metrics.json()
        assert body["turns"]["failed"] >= 1
        assert body["models"]["errors"] >= 1
        assert body["http"]["requests_total"] >= 3

        trace = client.get(f"/api/v1/observability/traces/{TRACE_ID}")
        assert trace.status_code == 200, trace.text
        trace_body = trace.json()
        assert trace_body["trace_id"] == str(TRACE_ID)
        assert {event["trace_id"] for event in trace_body["events"]} == {str(TRACE_ID)}
        assert any(event["type"] == "TURN_FAILED" for event in trace_body["events"])


def wait_for_failed_turn(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 5
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/sessions/{session_id}")
        assert response.status_code == 200, response.text
        latest = response.json()
        turn = latest["latest_turn"]
        if turn and turn["status"] == "FAILED":
            return latest
        time.sleep(0.02)
    raise AssertionError(f"turn did not fail: {latest}")
