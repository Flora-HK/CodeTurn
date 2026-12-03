from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CODETURN_",
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )

    app_name: str = "CodeTurn"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    host: str = "127.0.0.1"
    port: int = 8000
    api_token: SecretStr | None = None
    database_url: SecretStr | None = None
    allowed_workspace_root: Path | None = None
    workspace_root: Path | None = None
    artifact_root: Path | None = None
    model_base_url: str | None = None
    model_api_key: SecretStr | None = None
    model_name: str | None = None
    model_provider: Literal["auto", "mock"] = "auto"
    model_temperature: float = Field(default=0.0, ge=0, le=2)
    model_json_mode: bool = True
    model_timeout_seconds: float = Field(default=60.0, gt=0)
    model_max_retries: int = Field(default=2, ge=0, le=10)
    model_retry_base_delay_seconds: float = Field(default=0.25, ge=0, le=30)
    model_retry_max_delay_seconds: float = Field(default=4.0, ge=0, le=120)
    model_retry_jitter_ratio: float = Field(default=0.2, ge=0, le=1)
    model_fallback_provider: Literal["mock", "none"] = "mock"
    model_input_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)
    model_output_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)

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
