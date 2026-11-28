from pathlib import Path

import pytest
from pydantic import ValidationError

from repairpilot.config.settings import Settings


def test_settings_have_local_defaults() -> None:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.api_prefix == "/api/v1"


def test_production_requires_api_token() -> None:
    with pytest.raises(ValidationError, match="api_token"):
        Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            environment="production",
        )


def test_non_loopback_host_requires_api_token() -> None:
    with pytest.raises(ValidationError, match="api_token"):
        Settings(_env_file=None, host="0.0.0.0")  # pyright: ignore[reportCallIssue]


def test_database_url_is_secret_and_optional(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("REPAIRPILOT_DATABASE_URL", raising=False)
    default = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    configured = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        database_url="postgresql+asyncpg://user:secret@localhost/test",
    )

    assert default.database_url is None
    assert configured.database_url is not None
    assert "secret" not in repr(configured)
    assert str(configured.database_url) == "**********"


def test_artifact_root_must_be_outside_workspace_root(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="artifact_root"):
        Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            workspace_root=tmp_path / "runtime",
            artifact_root=tmp_path / "runtime" / "artifacts",
        )


def test_openai_compatible_settings_keep_api_key_secret() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        model_base_url="https://model.example/v1",
        model_api_key="secret-model-key",
        model_name="generic-model",
        model_temperature=0.2,
        model_thinking="disabled",
        model_json_mode=True,
        model_input_cost_per_million_usd="1.25",
        model_output_cost_per_million_usd="5.00",
    )

    assert settings.model_base_url == "https://model.example/v1"
    assert settings.model_name == "generic-model"
    assert settings.model_temperature == 0.2
    assert settings.model_thinking == "disabled"
    assert settings.model_json_mode is True
    assert settings.model_api_key is not None
    assert "secret-model-key" not in repr(settings)


def test_model_temperature_and_timeout_are_bounded() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model_temperature=3.0)  # pyright: ignore[reportCallIssue]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model_timeout_seconds=0)  # pyright: ignore[reportCallIssue]
