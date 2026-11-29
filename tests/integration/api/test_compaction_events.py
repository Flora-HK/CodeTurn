import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def test_api_emits_compaction_and_checkpoint_events(tmp_path: Path) -> None:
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
            headers={"Idempotency-Key": "create-compaction-api-0001"},
            json={"mode": "CHAT", "title": "API compaction"},
        ).json()
        sent = client.post(
            f"/api/v1/sessions/{created['id']}/messages",
            headers={"Idempotency-Key": "send-compaction-api-0001"},
            json={
                "content": "必须保留这个目标。" + ("分析失败测试。" * 5000),
                "expected_session_version": created["version"],
            },
        )
        assert sent.status_code == 202, sent.text
        detail = wait_for_completed(client, created["id"])
        assert detail["session_context_artifact_id"] is not None

        events = client.get(f"/api/v1/sessions/{created['id']}/events").json()
        types = [event["type"] for event in events]
        assert types.index("CONTEXT_COMPACTION_STARTED") < types.index(
            "CONTEXT_COMPACTED"
        )
        assert "CHECKPOINT_SAVED" in types
        compacted = next(
            event for event in events if event["type"] == "CONTEXT_COMPACTED"
        )
        assert compacted["payload"]["summary_artifact_id"]
        assert len(compacted["payload"]["source_event_range"]) == 2

        artifacts = client.get(
            f"/api/v1/sessions/{created['id']}/artifacts"
        ).json()
        assert any(artifact["kind"] == "SUMMARY" for artifact in artifacts)


def wait_for_completed(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 10
    latest: dict = {}
    while time.monotonic() < deadline:
        latest = client.get(f"/api/v1/sessions/{session_id}").json()
        turn = latest["latest_turn"]
        if turn and turn["status"] == "COMPLETED":
            return latest
        if turn and turn["status"] == "FAILED":
            raise AssertionError(f"turn failed: {latest}")
        time.sleep(0.02)
    raise AssertionError(f"turn did not complete: {latest}")
