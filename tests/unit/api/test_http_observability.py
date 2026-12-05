from uuid import UUID

from fastapi.testclient import TestClient

from codeturn.api.app import create_app
from codeturn.config.settings import Settings

TRACE_ID = UUID("22222222-2222-4222-8222-222222222222")


def test_request_echoes_trace_id_and_records_http_metrics() -> None:
    app = create_app(Settings(_env_file=None))

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/health/live",
            headers={"X-Trace-ID": str(TRACE_ID)},
        )

    assert response.status_code == 200
    assert response.headers["X-Trace-ID"] == str(TRACE_ID)
    snapshot = app.state.http_metrics.snapshot()
    assert snapshot.requests_total == 1
    assert snapshot.responses_by_status == {"200": 1}
    assert snapshot.latency_ms.p50_ms is not None
    assert snapshot.latency_ms.p95_ms is not None


def test_generated_trace_id_is_returned_when_header_is_missing() -> None:
    app = create_app(Settings(_env_file=None))

    with TestClient(app) as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert UUID(response.headers["X-Trace-ID"])


def test_invalid_trace_id_is_rejected_with_a_generated_trace() -> None:
    app = create_app(Settings(_env_file=None))

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/health/live",
            headers={"X-Trace-ID": "not-a-uuid"},
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "TRACE_ID_INVALID"
    assert UUID(response.headers["X-Trace-ID"])
