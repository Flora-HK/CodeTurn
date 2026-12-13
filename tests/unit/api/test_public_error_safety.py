from fastapi.testclient import TestClient

from codeturn.api.app import create_app
from codeturn.api.errors import public_error_body
from codeturn.config.settings import Settings


def test_public_error_body_drops_exception_canary() -> None:
    body = public_error_body(
        code="VALIDATION_ERROR",
        request_id="trace-1",
    )

    assert body == {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "request validation failed",
            "trace_id": "trace-1",
        }
    }


def test_validation_error_handler_does_not_echo_exception_text() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
        )
    )

    @app.get("/raise-canary")
    def raise_canary() -> None:
        raise ValueError("B03_ERROR_CANARY")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/raise-canary")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["message"] == "request validation failed"
    assert "B03_ERROR_CANARY" not in response.text
