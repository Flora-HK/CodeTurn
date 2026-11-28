from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="REPAIRPILOT_",
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )

    app_name: str = "RepairPilot"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    host: str = "127.0.0.1"
    port: int = 8000
    allowed_workspace_root: Path | None = None
    workspace_root: Path | None = None
    artifact_root: Path | None = None
    api_token: SecretStr | None = None
    database_url: SecretStr | None = None
    model_base_url: str | None = None
    model_api_key: SecretStr | None = None
    model_name: str | None = None
    model_temperature: float = Field(default=0.0, ge=0, le=2)
    model_thinking: Literal["enabled", "disabled"] | None = None
    model_json_mode: bool = False
    model_timeout_seconds: float = Field(default=60.0, gt=0)
    model_input_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)
    model_output_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)
    run_real_model_tests: bool = False

    @model_validator(mode="after")
    def validate_security(self) -> Settings:
        if self.host not in {"127.0.0.1", "::1", "localhost"} and self.api_token is None:
            raise ValueError("api_token is required for non-loopback hosts")
        if self.environment == "production" and self.api_token is None:
            raise ValueError("api_token is required in production")
        if (
            self.workspace_root is not None
            and self.artifact_root is not None
            and self.artifact_root.resolve().is_relative_to(self.workspace_root.resolve())
        ):
            raise ValueError("artifact_root must be outside workspace_root")
        return self


def get_settings() -> Settings:
    return Settings()
