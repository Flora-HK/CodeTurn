from typing import cast

from fastapi import Depends, FastAPI

from repairpilot.api.auth import require_operator_token
from tests.contract.api.conftest import client_for


def test_configured_token_rejects_missing_bearer() -> None:
    client = client_for(api_token="secret-token")
    app = cast(FastAPI, client.app)

    @app.get("/protected", dependencies=[Depends(require_operator_token)])
    def protected() -> dict[str, str]:
        return {"status": "ok"}

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_configured_token_rejects_invalid_bearer() -> None:
    client = client_for(api_token="secret-token")
    app = cast(FastAPI, client.app)

    @app.get("/protected", dependencies=[Depends(require_operator_token)])
    def protected() -> dict[str, str]:
        return {"status": "ok"}

    response = client.get("/protected", headers={"Authorization": "Bearer wrong"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_configured_token_accepts_exact_bearer() -> None:
    client = client_for(api_token="secret-token")
    app = cast(FastAPI, client.app)

    @app.get("/protected", dependencies=[Depends(require_operator_token)])
    def protected() -> dict[str, str]:
        return {"status": "ok"}

    response = client.get("/protected", headers={"Authorization": "Bearer secret-token"})

    assert response.status_code == 200


def test_loopback_development_can_run_without_token() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)

    @app.get("/protected", dependencies=[Depends(require_operator_token)])
    def protected() -> dict[str, str]:
        return {"status": "ok"}

    assert client.get("/protected").status_code == 200
