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
