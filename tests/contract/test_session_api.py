import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.api.app import create_app
from codeturn.api.schemas import SendMessageRequest
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.config.settings import Settings
from codeturn.domain.model import ModelResponse

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


def test_project_binding_cannot_change_through_a_message() -> None:
    with pytest.raises(ValidationError):
        SendMessageRequest.model_validate(
            {
                "content": "Switch repositories",
                "expected_session_version": 1,
                "repository_path": "another-repository",
            }
        )


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_session_api_creates_chats_streams_history_and_unarchives() -> None:
    provider = ScriptedModelProvider(
        (
            ModelResponse(
                content=(
                    '{"type":"RESPOND","schema_version":"codeturn-v1",'
                    '"content":"A runtime coordinates decisions and tools."}'
                ),
                input_tokens=4,
                output_tokens=3,
            ),
        )
    )
    service = SessionService(
        repository=InMemorySessionRepository(),
        provider=provider,
        clock=Clock(),
        id_factory=ids(),
        run_scheduled_turns=True,
    )
    app = create_app(Settings(_env_file=None), session_service=service)

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/sessions",
            headers={"Idempotency-Key": "create-session-contract-0001"},
            json={"mode": "CHAT", "title": "Runtime overview"},
        )
        assert created.status_code == 201, created.text
        session = created.json()

        sent = client.post(
            f"/api/v1/sessions/{session['id']}/messages",
            headers={"Idempotency-Key": "send-message-contract-0001"},
            json={
                "content": "What does the runtime do?",
                "expected_session_version": session["version"],
            },
        )
        assert sent.status_code == 202, sent.text

        deadline = time.monotonic() + 2
        detail = {}
        while time.monotonic() < deadline:
            response = client.get(f"/api/v1/sessions/{session['id']}")
            assert response.status_code == 200
            detail = response.json()
            if detail["latest_turn"] and detail["latest_turn"]["status"] == "COMPLETED":
                break
            time.sleep(0.01)
        assert detail["latest_turn"]["status"] == "COMPLETED", detail
        assert [message["role"] for message in detail["messages"]] == [
            "USER",
            "ASSISTANT",
        ]

        turn = detail["latest_turn"]
        plan = client.get(
            f"/api/v1/sessions/{session['id']}/turns/{turn['id']}/plan"
        )
        assert plan.status_code == 200, plan.text
        plan_body = plan.json()
        assert len(plan_body["steps"]) == 1
        assert plan_body["steps"][0]["step_id"] == plan_body["current_step_id"]
        assert plan_body["steps"][0]["decision_type"] == "RESPOND"
        assert "A runtime coordinates decisions and tools." not in plan.text
        assert "content" not in plan_body["steps"][0]

        events = client.get(f"/api/v1/sessions/{session['id']}/events")
        assert events.status_code == 200
        assert events.json()[-1]["type"] == "TURN_COMPLETED"

        archived = client.post(
            f"/api/v1/sessions/{session['id']}/archive",
            headers={"Idempotency-Key": "archive-session-contract-0001"},
            json={"expected_session_version": detail["version"]},
        )
        assert archived.status_code == 200, archived.text
        assert archived.json()["status"] == "ARCHIVED"

        restored = client.post(
            f"/api/v1/sessions/{session['id']}/unarchive",
            headers={"Idempotency-Key": "unarchive-session-contract-001"},
            json={"expected_session_version": archived.json()["version"]},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["status"] == "ACTIVE"
