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
    model_context_window_tokens: int = Field(default=128_000, gt=0)
    model_max_output_tokens: int = Field(default=16_000, gt=0)
    model_safety_margin_tokens: int = Field(default=4_000, ge=0)
    model_max_retries: int = Field(default=2, ge=0, le=10)
    model_retry_base_delay_seconds: float = Field(default=0.25, ge=0, le=30)
    model_retry_max_delay_seconds: float = Field(default=4.0, ge=0, le=120)
    model_retry_jitter_ratio: float = Field(default=0.2, ge=0, le=1)
    model_fallback_provider: Literal["mock", "none"] = "mock"
    model_input_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)
    model_output_cost_per_million_usd: Decimal | None = Field(default=None, ge=0)
    repository_code_embedding_model: str = "jinaai/jina-embeddings-v2-base-code"
    repository_multilingual_embedding_model: str = "intfloat/multilingual-e5-large"
    repository_reranker_model: str = "BAAI/bge-reranker-base"
    repository_model_cache_root: Path | None = None
    repository_index_root: Path | None = None
    repository_scan_max_files: int = Field(default=20_000, ge=1, le=20_000)
    repository_scan_max_file_bytes: int = Field(
        default=1_048_576,
        ge=1_024,
        le=16_777_216,
    )
    repository_map_max_tokens: int = Field(default=1_500, ge=64, le=16_000)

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
        if (
            self.workspace_root is not None
            and self.repository_model_cache_root is not None
            and self.repository_model_cache_root.resolve().is_relative_to(
                self.workspace_root.resolve()
            )
        ):
            raise ValueError("repository model cache must be outside workspace_root")
        if (
            self.workspace_root is not None
            and self.repository_index_root is not None
            and self.repository_index_root.resolve().is_relative_to(
                self.workspace_root.resolve()
            )
        ):
            raise ValueError("repository index root must be outside workspace_root")
        if (
            self.model_context_window_tokens
            <= self.model_max_output_tokens + self.model_safety_margin_tokens
        ):
            raise ValueError("model context window must leave usable input capacity")
        return self

    @property
    def effective_model_cache_root(self) -> Path:
        if self.repository_model_cache_root is not None:
            return self.repository_model_cache_root
        if self.artifact_root is None:
            raise ValueError("artifact_root is required for the repository model cache")
        return self.artifact_root / "model-cache" / "fastembed"

    @property
    def effective_repository_index_root(self) -> Path:
        if self.repository_index_root is not None:
            return self.repository_index_root
        if self.artifact_root is None:
            raise ValueError("artifact_root is required for the repository index")
        return self.artifact_root / "repository-index"


def get_settings() -> Settings:
    return Settings()
