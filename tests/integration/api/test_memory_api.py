import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.api.app import create_app
from codeturn.composition import build_application_services
from codeturn.config.settings import Settings
from codeturn.domain.enums import EventType
from codeturn.domain.errors import MemoryNotFound
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySearchHit,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)
from tests.integration.database.conftest import DATABASE_URL

NOW = datetime(2026, 12, 11, 18, tzinfo=UTC)
MEMORY_ID = UUID(int=110_001)
EVENT_ID = UUID(int=110_002)
TOKEN = "memory-api-token"


def record(
    *,
    status: MemoryStatus = MemoryStatus.ADMITTED,
    namespace: str = "user/local-operator",
) -> MemoryRecord:
    return MemoryRecord(
        memory_id=MEMORY_ID,
        revision=1,
        namespace=namespace,
        kind=MemoryKind.PROJECT_FACT,
        content="private memory body",
        content_hash="a" * 64,
        source_kind=MemorySourceKind.EXPLICIT_USER,
        source_event_ids=(EVENT_ID,),
        source_artifact_ids=(),
        source_hashes=("b" * 64,),
        valid_from=NOW,
        valid_to=None,
        supersedes=(),
        superseded_by=None,
        verification=MemoryVerification.USER_CONFIRMED,
        sensitivity=MemorySensitivity.PROJECT_PRIVATE,
        status=status,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeMemoryService:
    def __init__(self) -> None:
        self.records = [record()]
        self.admitted: dict[str, Any] | None = None

    async def admit(self, **values: Any) -> MemoryRecord:
        self.admitted = values
        return self.records[0]

    async def search(
        self,
        query: str,
        *,
        namespace: str,
        limit: int = 10,
    ) -> tuple[MemorySearchHit, ...]:
        assert query == "API"
        assert namespace == "user/local-operator"
        assert limit == 5
        return (MemorySearchHit(record=self.records[0], score=1.0),)

    async def revoke(
        self,
        memory_id: UUID,
        *,
        expected_namespace: str,
    ) -> MemoryRecord:
        assert memory_id == MEMORY_ID
        assert expected_namespace == "user/local-operator"
        if self.records[0].namespace != expected_namespace:
            raise MemoryNotFound("memory was not found")
        self.records[0] = record(status=MemoryStatus.REVOKED)
        return self.records[0]


def client() -> tuple[TestClient, FakeMemoryService]:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        api_token=SecretStr(TOKEN),
    )
    service = FakeMemoryService()
    app = create_app(settings, memory_service=service)  # type: ignore[arg-type]
    return TestClient(app, raise_server_exceptions=False), service


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.mark.integration
def test_memory_api_admits_searches_and_revokes_without_returning_body() -> None:
    test_client, service = client()

    admitted = test_client.post(
        "/api/v1/memories",
        headers=headers(),
        json={
            "namespace": "user/local-operator",
            "kind": "PROJECT_FACT",
            "content": "The public API must remain stable.",
            "source_kind": "EXPLICIT_USER",
            "source_event_ids": [str(EVENT_ID)],
        },
    )
    searched = test_client.get(
        "/api/v1/memories/search",
        headers=headers(),
        params={"query": "API", "limit": 5},
    )
    revoked = test_client.post(
        f"/api/v1/memories/{MEMORY_ID}/revoke",
        headers=headers(),
    )

    assert admitted.status_code == 201, admitted.text
    assert searched.status_code == 200, searched.text
    assert revoked.status_code == 200, revoked.text
    assert admitted.json()["memory_id"] == str(MEMORY_ID)
    assert searched.json()[0]["memory_id"] == str(MEMORY_ID)
    assert revoked.json()["status"] == "REVOKED"
    assert "content" not in admitted.json()
    assert "content" not in searched.json()[0]
    assert "content" not in revoked.json()
    assert service.admitted is not None
    assert service.admitted["namespace"] == "user/local-operator"


@pytest.mark.integration
def test_memory_api_rejects_other_namespace_and_missing_auth() -> None:
    test_client, _ = client()

    rejected = test_client.post(
        "/api/v1/memories",
        headers=headers(),
        json={
            "namespace": "user/operator-b",
            "kind": "PROJECT_FACT",
            "content": "The public API must remain stable.",
            "source_kind": "EXPLICIT_USER",
            "source_event_ids": [str(EVENT_ID)],
        },
    )
    unauthorized = test_client.get(
        "/api/v1/memories/search",
        params={"query": "API"},
    )

    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "VALIDATION_ERROR"
    assert unauthorized.status_code == 401


@pytest.mark.integration
def test_memory_api_cannot_revoke_memory_from_another_namespace() -> None:
    test_client, service = client()
    service.records[0] = record(namespace="user/operator-b")

    response = test_client.post(
        f"/api/v1/memories/{MEMORY_ID}/revoke",
        headers=headers(),
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "MEMORY_NOT_FOUND"
    assert service.records[0].namespace == "user/operator-b"
    assert service.records[0].status is MemoryStatus.ADMITTED


@pytest.mark.integration
def test_composed_memory_service_persists_search_revoke_and_audit_events() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=DATABASE_URL,
    )
    async def scenario() -> None:
        services = build_application_services(
            settings,
            provider=DemoModelProvider(),
        )
        try:
            chat = await services.session_service.create_session(
                mode="CHAT",
                title="Composed memory service",
                idempotency_key="memory-composed-session-0001",
            )
            sent = await services.session_service.send_message(
                chat.id,
                content="Remember the stable public API.",
                expected_session_version=chat.version,
                idempotency_key="memory-composed-message-0001",
            )
            await services.session_service.wait_for_idle()
            events = await services.session_service.list_events(chat.id)
            source_event = next(
                event
                for event in events
                if event.type is EventType.USER_MESSAGE_RECORDED
                and event.turn_id == sent.turn.id
            )
            admitted = await services.memory_service.admit(
                namespace="user/local-operator",
                kind=MemoryKind.PROJECT_FACT,
                content="Remember the stable public API.",
                source_kind=MemorySourceKind.EXPLICIT_USER,
                source_event_ids=(source_event.event_id,),
            )
            hits = await services.memory_service.search(
                "API",
                namespace="user/local-operator",
            )
            revoked = await services.memory_service.revoke(
                admitted.memory_id,
                expected_namespace="user/local-operator",
            )
            events = await services.session_service.list_events(chat.id)

            assert [hit.record.memory_id for hit in hits] == [admitted.memory_id]
            assert revoked.status is MemoryStatus.REVOKED
            assert [event.type.value for event in events[-2:]] == [
                "MEMORY_ADMITTED",
                "MEMORY_REVOKED",
            ]
        finally:
            await services.dispose()

    asyncio.run(scenario())
