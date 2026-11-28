from typing import cast

from fastapi import FastAPI, Query

from repairpilot.application.errors import RunNotFound
from tests.contract.api.conftest import client_for


def test_application_error_uses_stable_envelope() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)

    @app.get("/missing")
    async def missing() -> None:
        raise RunNotFound("run was not found")

    response = client.get("/missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RUN_NOT_FOUND"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_does_not_echo_input_values() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)

    @app.get("/validated")
    async def validated(value: int = Query()) -> dict[str, int]:
        return {"value": value}

    response = client.get("/validated", params={"value": "private prompt"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "private prompt" not in response.text


def test_internal_error_does_not_leak_exception_text() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("database password is secret")

    response = client.get("/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text
