from collections.abc import Awaitable, Callable
from typing import cast

from fastapi.testclient import TestClient

from repairpilot.api.app import create_app
from repairpilot.application.runs import RunService
from repairpilot.config.settings import Settings

ReadinessProbe = Callable[[], Awaitable[bool]]


def client_for(
    *,
    api_token: str | None = None,
    ready: bool = True,
    run_service: RunService | None = None,
) -> TestClient:
    async def readiness() -> bool:
        return ready

    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        api_token=api_token,
    )
    return TestClient(
        create_app(
            settings,
            run_service or cast(RunService, object()),
            readiness,
        ),
        raise_server_exceptions=False,
    )
