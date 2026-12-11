from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import FastAPI

from codeturn.adapters.artifacts.local import LocalArtifactWriter
from codeturn.adapters.database.artifact_store import PostgresArtifactStore
from codeturn.adapters.database.checkpoint_store import PostgresCheckpointStore
from codeturn.adapters.database.engine import create_database_engine, create_session_factory
from codeturn.adapters.database.lease_store import PostgresLeaseStore
from codeturn.adapters.database.memory_store import PostgresMemoryStore
from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.model.fallback import FallbackModelProvider
from codeturn.adapters.model.mock import DemoModelProvider, ScriptedModelProvider
from codeturn.adapters.model.openai_compatible import OpenAICompatibleProvider
from codeturn.adapters.model.resilient import (
    ModelReliabilityMetrics,
    ReliableModelProvider,
    RetryPolicy,
)
from codeturn.adapters.model.summary import DeterministicContextSummarizer
from codeturn.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from codeturn.adapters.sandbox.policy import TestCommandPolicy
from codeturn.adapters.search.embeddings import (
    FastEmbedEmbeddingProvider,
    FastEmbedModelManager,
)
from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.search.reranker import FastEmbedReranker
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.repository import WorkspaceRepositorySearchHandler
from codeturn.adapters.tools.tests import WorkspaceTestHandlers
from codeturn.adapters.tools.wiring import build_workspace_tool_handlers
from codeturn.adapters.workspace.folder_picker import WindowsRepositoryPicker
from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.api.app import create_app
from codeturn.application.memory_service import MemoryService
from codeturn.application.session_service import SessionService
from codeturn.config.settings import Settings, get_settings
from codeturn.domain.model import ModelResponse
from codeturn.ports.memory_store import MemoryStore
from codeturn.ports.model_provider import ModelProvider
from codeturn.runtime.session_compactor import SessionContextCompactor
from codeturn.runtime.tools.registry import ToolRuntime


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    session_service: SessionService
    memory_service: MemoryService
    model_metrics: ModelReliabilityMetrics | None
    memory_store: MemoryStore
    dispose: Callable[[], Any]


def build_application_services(
    settings: Settings,
    *,
    provider: ModelProvider | None = None,
) -> ApplicationServices:
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    repository = PostgresSessionRepository(sessions)
    lease_store = PostgresLeaseStore(sessions)
    memory_store = PostgresMemoryStore(sessions)
    memory_service = MemoryService(
        store=memory_store,
        repository=repository,
        clock=lambda: datetime.now(UTC),
        id_factory=uuid4,
    )
    raw_provider = provider or provider_from_settings(settings)
    selected_provider = raw_provider
    title_provider = raw_provider
    model_metrics = None
    if provider is None:
        selected_provider = reliable_provider_from_settings(raw_provider, settings)
        model_metrics = selected_provider.metrics
    workspace_runtime = None
    tool_runtime = None
    artifact_store = None
    checkpoint_store = None
    context_compactor = None
    if (
        settings.allowed_workspace_root is not None
        and settings.workspace_root is not None
        and settings.artifact_root is not None
    ):
        handles = WorkspaceHandleStore()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=settings.allowed_workspace_root,
            workspace_root=settings.workspace_root,
            clock=lambda: datetime.now(UTC),
            id_factory=uuid4,
            handles=handles,
        )
        artifact_store = PostgresArtifactStore(
            writer=LocalArtifactWriter(
                artifact_root=settings.artifact_root,
                clock=lambda: datetime.now(UTC),
                id_factory=uuid4,
            ),
            session_factory=sessions,
        )
        checkpoint_store = PostgresCheckpointStore(sessions)
        context_compactor = SessionContextCompactor(
            artifacts=artifact_store,
            summarizer=DeterministicContextSummarizer(),
            clock=lambda: datetime.now(UTC),
            id_factory=uuid4,
        )
        files = WorkspaceFileHandlers(handles)
        git = WorkspaceGitHandlers(handles=handles, artifacts=artifact_store)
        sandbox = DockerSandboxProvider(
            handles=handles,
            artifacts=artifact_store,
            image="repairpilot-sandbox:py314-v1",
            limits=SandboxLimits(
                cpu=1.0,
                memory_bytes=512 * 1024 * 1024,
                pids=64,
                max_file_bytes=1_048_576,
                max_open_files=128,
            ),
        )
        tests = WorkspaceTestHandlers(
            sandbox=sandbox,
            policy=TestCommandPolicy(),
        )
        embedding_models = FastEmbedModelManager(
            cache_dir=settings.effective_model_cache_root
        )
        repository_index = LocalRepositoryIndex(
            index_root=settings.effective_repository_index_root,
            handles=handles,
            embedding_provider=FastEmbedEmbeddingProvider(embedding_models),
            reranker=FastEmbedReranker(cache_dir=settings.effective_model_cache_root),
        )
        repository_search = WorkspaceRepositorySearchHandler(
            handles=handles,
            index=repository_index,
            artifacts=artifact_store,
        )
        tool_runtime = ToolRuntime(
            handlers=build_workspace_tool_handlers(
                files=files,
                git=git,
                tests=tests,
                repository=repository_search,
            )
        )
    service = SessionService(
        repository=repository,
        provider=selected_provider,
        title_provider=title_provider,
        generate_titles=True,
        clock=lambda: datetime.now(UTC),
        id_factory=uuid4,
        run_scheduled_turns=True,
        workspace_runtime=workspace_runtime,
        tool_runtime=tool_runtime,
        artifact_store=artifact_store,
        checkpoint_store=checkpoint_store,
        lease_store=lease_store,
        context_compactor=context_compactor,
    )

    async def dispose() -> None:
        await service.shutdown()
        await engine.dispose()

    return ApplicationServices(
        session_service=service,
        memory_service=memory_service,
        model_metrics=model_metrics,
        memory_store=memory_store,
        dispose=dispose,
    )


def create_api_app(
    settings: Settings | None = None,
    *,
    provider: ModelProvider | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    services = build_application_services(app_settings, provider=provider)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        _ = app
        await services.session_service.recover()
        try:
            yield
        finally:
            await services.dispose()

    app = create_app(
        app_settings,
        session_service=services.session_service,
        memory_service=services.memory_service,
        repository_picker=WindowsRepositoryPicker(),
        lifespan=lifespan,
    )
    app.state.model_metrics = services.model_metrics
    return app


def provider_from_settings(settings: Settings) -> ModelProvider:
    if settings.model_provider == "mock":
        return DemoModelProvider()
    configured = (
        settings.model_base_url,
        settings.model_api_key,
        settings.model_name,
    )
    if not any(configured):
        return DemoModelProvider()
    if not all(configured):
        raise ValueError("model base URL, API key and name must be configured together")
    assert settings.model_base_url is not None
    assert settings.model_api_key is not None
    assert settings.model_name is not None
    return OpenAICompatibleProvider(
        base_url=settings.model_base_url,
        api_key=settings.model_api_key.get_secret_value(),
        model=settings.model_name,
        temperature=settings.model_temperature,
        json_mode=settings.model_json_mode,
        timeout_seconds=settings.model_timeout_seconds,
        context_window_tokens=settings.model_context_window_tokens,
        provider_max_output_tokens=settings.model_max_output_tokens,
        safety_margin_tokens=settings.model_safety_margin_tokens,
        input_cost_per_million_usd=settings.model_input_cost_per_million_usd,
        output_cost_per_million_usd=settings.model_output_cost_per_million_usd,
    )


def reliable_provider_from_settings(
    primary: ModelProvider,
    settings: Settings,
) -> ReliableModelProvider:
    fallback = (
        FallbackModelProvider()
        if settings.model_fallback_provider == "mock"
        else None
    )
    return ReliableModelProvider(
        primary,
        policy=RetryPolicy(
            max_attempts=settings.model_max_retries + 1,
            initial_backoff_seconds=settings.model_retry_base_delay_seconds,
            max_backoff_seconds=settings.model_retry_max_delay_seconds,
            jitter_ratio=settings.model_retry_jitter_ratio,
        ),
        fallback=fallback,
    )


def mock_provider_with_responses(*responses: str) -> ScriptedModelProvider:
    return ScriptedModelProvider(
        tuple(
            ModelResponse(content=content, input_tokens=1, output_tokens=1) for content in responses
        )
    )
