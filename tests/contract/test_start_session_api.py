from datetime import UTC, datetime
from uuid import UUID

from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.api.app import create_app
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.config.settings import Settings
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.destroyed = False

    async def create(self, spec):
        assert spec.repository_ref is None
        return WorkspaceRef(
            workspace_id=UUID(int=80_001),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def destroy(self, workspace):
        _ = workspace
        self.destroyed = True


def test_start_session_api_atomically_creates_first_turn() -> None:
    service = SessionService(
        repository=InMemorySessionRepository(),
        provider=ScriptedModelProvider(()),
        clock=lambda: NOW,
        workspace_runtime=FakeWorkspaceRuntime(),
        run_scheduled_turns=False,
    )
    app = create_app(Settings(_env_file=None), session_service=service)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/sessions/start",
            headers={"Idempotency-Key": "start-session-api-0001"},
            json={
                "title": "检查默认工作区",
                "initial_message": "请列出当前目录",
            },
        )

        assert response.status_code == 201, response.text
        started = response.json()
        assert started["session"]["repository_ref"] is None
        assert started["turn"]["status"] == "QUEUED"

        detail = client.get(f"/api/v1/sessions/{started['session']['id']}")
        assert detail.status_code == 200
        assert [message["content"] for message in detail.json()["messages"]] == [
            "请列出当前目录"
        ]

        renamed = client.patch(
            f"/api/v1/sessions/{started['session']['id']}",
            headers={"Idempotency-Key": "rename-session-api-0001"},
            json={
                "title": "手动名称",
                "expected_session_version": started["session"]["version"],
            },
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["title"] == "手动名称"
