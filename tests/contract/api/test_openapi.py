import json
from pathlib import Path
from typing import cast

from fastapi import FastAPI

from tests.contract.api.conftest import client_for

SNAPSHOT = Path(__file__).with_name("openapi-v1.json")


def test_openapi_contract_matches_snapshot() -> None:
    client = client_for()
    app = cast(FastAPI, client.app)

    assert app.openapi() == json.loads(SNAPSHOT.read_text(encoding="utf-8"))
