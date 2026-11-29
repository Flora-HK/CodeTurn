import asyncio
from pathlib import Path

import pytest

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.adapters.model.openai_compatible import OpenAICompatibleProvider
from repairpilot.application.runs import RunService
from repairpilot.composition import (
    application_services,
    configured_provider_profiles,
    create_api_app,
    provider_for_profile,
)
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


def test_application_services_shutdown_run_tasks_on_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:pass@127.0.0.1:5433/test",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )

    async def scenario() -> None:
        shutdown_called = asyncio.Event()
        original_shutdown = RunService.shutdown

        async def tracked_shutdown(self: RunService) -> None:
            shutdown_called.set()
            await original_shutdown(self)

        monkeypatch.setattr(RunService, "shutdown", tracked_shutdown)
        async with application_services(
            settings,
            fixture_sources={},
            provider_factory=lambda profile: ScriptedModelProvider(()),
        ):
            assert not shutdown_called.is_set()

        assert shutdown_called.is_set()

    asyncio.run(scenario())


def test_provider_profiles_depend_on_complete_configuration(tmp_path: Path) -> None:
    base = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:pass@127.0.0.1:5433/test",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
    )
    configured = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url="postgresql+asyncpg://user:pass@127.0.0.1:5433/test",
        workspace_root=tmp_path / "workspaces",
        artifact_root=tmp_path / "artifacts",
        model_base_url="https://model.example/v1",
        model_api_key="secret-model-key",
        model_name="generic-model",
    )

    assert configured_provider_profiles(base) == frozenset({"mock"})
    assert configured_provider_profiles(configured) == frozenset({"mock", "openai-compatible"})
    provider = provider_for_profile(configured, "openai-compatible")
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.model == "generic-model"


def test_incomplete_real_provider_configuration_fails_without_secret() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        model_base_url="https://model.example/v1",
        model_api_key="secret-model-key",
    )

    with pytest.raises(ValueError, match="model_name") as captured:
        configured_provider_profiles(settings)

    assert "secret-model-key" not in str(captured.value)
