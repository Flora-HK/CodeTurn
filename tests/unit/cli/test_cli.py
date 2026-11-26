import pytest
from typer.testing import CliRunner

from repairpilot.cli.main import app


def test_version_command() -> None:
    result = CliRunner().invoke(app, ["version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"


def test_version_option() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "0.1.0"


def test_doctor_reports_configuration() -> None:
    result = CliRunner().invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "environment=" in result.stdout


def test_doctor_does_not_print_api_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REPAIRPILOT_API_TOKEN", "super-secret-token")

    result = CliRunner().invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "super-secret-token" not in result.stdout
    assert "api_token=configured" in result.stdout
