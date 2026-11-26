import uuid

from fastapi.testclient import TestClient

from repairpilot.api.app import create_app
from repairpilot.config.settings import Settings


def test_request_id_is_returned() -> None:
    settings = Settings(_env_file=None, environment="test")  # pyright: ignore[reportCallIssue]
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/api/v1/health/live")

    assert uuid.UUID(response.headers["X-Request-ID"])


def test_valid_request_id_is_preserved() -> None:
    request_id = "00000000-0000-4000-8000-000000000001"
    settings = Settings(_env_file=None, environment="test")  # pyright: ignore[reportCallIssue]
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/health/live",
            headers={"X-Request-ID": request_id},
        )

    assert response.headers["X-Request-ID"] == request_id
