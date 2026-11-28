import asyncio
from pathlib import Path

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.composition import application_services, create_api_app
from repairpilot.config.settings import Settings


def test_composition_builds_shared_services(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:pass@127.0.0.1:5433/test",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )

    async def scenario() -> None:
        async with application_services(
            settings,
            fixture_sources={"fixture-null-guard": source},
            provider_factory=lambda profile: ScriptedModelProvider(()),
        ) as services:
            assert services.run_service is not None
            assert await services.readiness_probe() is False

    asyncio.run(scenario())


def test_composition_api_factory_builds_app(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:pass@127.0.0.1:5433/test",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )

    app = create_api_app(
        settings,
        fixture_sources={},
        provider_factory=lambda profile: ScriptedModelProvider(()),
    )

    assert "/api/v1/agent/runs" in app.openapi()["paths"]
