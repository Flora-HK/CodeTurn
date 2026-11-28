from tests.contract.api.conftest import client_for


def test_live_health_returns_ok() -> None:
    with client_for() as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_health_reports_configuration() -> None:
    with client_for(ready=True) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_health_returns_503_when_dependency_is_unavailable() -> None:
    with client_for(ready=False) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_NOT_READY"
