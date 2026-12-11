from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from tests.integration.database.conftest import DATABASE_URL


@pytest.mark.integration
def test_start_chat_session_returns_created_session(tmp_path: Path) -> None:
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
        response = client.post(
            "/api/v1/sessions/start",
            headers={"Idempotency-Key": "start-chat-e2e-regression-0001"},
            json={
                "title": "Start chat",
                "initial_message": "请解释 Turn 与 Event 的关系。",
            },
        )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["session"]["id"]
    assert payload["session"]["mode"] == "PROJECT"
