from fastapi.testclient import TestClient

from repairpilot.api.app import create_app
from repairpilot.config.settings import Settings


def test_live_health_returns_ok() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    with TestClient(app) as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
