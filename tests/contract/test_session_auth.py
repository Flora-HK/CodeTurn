from fastapi.testclient import TestClient

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.api.app import create_app
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.config.settings import Settings


def test_non_loopback_api_requires_operator_token() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        host="0.0.0.0",
        api_token="test-operator-token",
    )
    service = SessionService(
        repository=InMemorySessionRepository(),
        provider=DemoModelProvider(),
        clock=__import__("datetime").datetime.now,
    )
    app = create_app(settings, session_service=service)

    with TestClient(app) as client:
        unauthorized = client.get("/api/v1/sessions")
        assert unauthorized.status_code == 401
        metrics_unauthorized = client.get("/api/v1/observability/metrics")
        assert metrics_unauthorized.status_code == 401
        authorized = client.get(
            "/api/v1/sessions",
            headers={"Authorization": "Bearer test-operator-token"},
        )
        assert authorized.status_code == 200
        metrics_authorized = client.get(
            "/api/v1/observability/metrics",
            headers={"Authorization": "Bearer test-operator-token"},
        )
        assert metrics_authorized.status_code == 200
