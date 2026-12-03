import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelRequest, ModelResponse
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


class TimeoutProvider:
    name = "timeout-primary"
    model = "timeout-v1"

    def __init__(self) -> None:
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        raise ModelProviderError(ModelFailureKind.TIMEOUT)


def test_configured_provider_uses_fallback_through_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = TimeoutProvider()
    monkeypatch.setattr(
        "codeturn.composition.provider_from_settings",
        lambda settings: primary,
    )
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
        allowed_workspace_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
        model_max_retries=1,
        model_retry_base_delay_seconds=0,
        model_retry_max_delay_seconds=0,
        model_retry_jitter_ratio=0,
        model_fallback_provider="mock",
    )
    app = create_api_app(settings)

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-reliability-api-0001"},
            json={"mode": "CHAT", "title": "Reliability"},
        )
        assert created.status_code == 201, created.text
        session = created.json()
        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-reliability-api-0001"},
            json={
                "content": "Exercise provider fallback",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text
        detail = wait_for_completed(client, session["id"])

    assert primary.calls == 2
    assert "降级" in detail["messages"][-1]["content"]
    metrics = app.state.model_metrics.snapshot()
    assert metrics.requests == 1
    assert metrics.provider_attempts == 3
    assert metrics.retries == 1
    assert metrics.fallback_successes == 1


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
