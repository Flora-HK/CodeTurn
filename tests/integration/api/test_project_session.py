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
    (repo / "service.py").write_text(
        "def service_name() -> str:\n    return 'billing'\n",
        encoding="utf-8",
    )
    git(repo, "add", "service.py")
    git(repo, "commit", "-m", "initial")


def action(action_type: str, **values) -> ModelResponse:
    content = {
        "schema_version": "codeturn-v1",
        "type": action_type,
        **values,
    }
    return ModelResponse(
        content=json.dumps(content, ensure_ascii=False),
        input_tokens=4,
        output_tokens=3,
    )


def test_project_session_api_analyzes_workspace_and_persists_diff_artifact(
    tmp_path: Path,
) -> None:
    sources = tmp_path / "sources"
    sources.mkdir()
    make_repo(sources)
    source_file = sources / "demo" / "service.py"
    original = source_file.read_bytes()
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
                reason="Read the service module",
            ),
            action(
                "CALL_TOOL",
                tool_name="git_diff",
                arguments={},
                reason="Inspect current diff",
            ),
            action(
                "RESPOND",
                content="The repository has a service module named billing.",
            ),
        )
    )
    app = create_api_app(settings, provider=provider)

    with TestClient(app, raise_server_exceptions=False) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-project-api-0001"},
            json={
                "mode": "PROJECT",
                "title": "Analyze service",
                "repository_path": "demo",
                "test_command": ["python", "-m", "pytest", "-q"],
            },
        )
        assert created.status_code == 201, created.text
        session = created.json()
        assert session["workspace_state"] == "READY"

        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-project-api-0001"},
            json={
                "content": "What is this repository?",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text
        detail = wait_for_completed(client, session["id"])
        assert detail["messages"][-1]["content"].startswith("The repository")

        events = client.get(f"/api/v1/sessions/{session['id']}/events").json()
        assert sum(event["type"] == "TOOL_FINISHED" for event in events) == 3
        artifacts = client.get(f"/api/v1/sessions/{session['id']}/artifacts")
        assert artifacts.status_code == 200, artifacts.text
        diff = next(item for item in artifacts.json() if item["kind"] == "DIFF")
        downloaded = client.get(
            f"/api/v1/sessions/{session['id']}/artifacts/{diff['artifact_id']}"
        )
        assert downloaded.status_code == 200
        assert downloaded.content == b""

    assert source_file.read_bytes() == original


def wait_for_completed(client: TestClient, session_id: str) -> dict:
    deadline = time.monotonic() + 8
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
