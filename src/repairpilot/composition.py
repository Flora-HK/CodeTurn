from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.database.artifact_store import PostgresArtifactStore
from repairpilot.adapters.database.engine import (
    create_database_engine,
    create_session_factory,
)
from repairpilot.adapters.database.event_store import PostgresEventStore
from repairpilot.adapters.database.idempotency_store import PostgresIdempotencyStore
from repairpilot.adapters.database.lease_store import PostgresLeaseStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.adapters.model.openai_compatible import OpenAICompatibleProvider
from repairpilot.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.adapters.tools.wiring import build_real_tool_handlers
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.api.app import ReadinessProbe, create_app
from repairpilot.application.execution import RunExecution
from repairpilot.application.recovery import (
    ResumableLoop,
    RunRecoveryService,
    build_checkpoint_writer,
)
from repairpilot.application.runs import (
    CreateRunCommand,
    RunService,
    repository_ref_for,
)
from repairpilot.config.settings import Settings, get_settings
from repairpilot.domain.enums import AcceptanceKind, ArtifactKind, TestStatus
from repairpilot.domain.errors import WorkspaceUnavailable
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.domain.workspace import WorkspaceSpec
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.context_builder import ContextBuilder
from repairpilot.runtime.context_models import SummaryWriter
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry

ProviderFactory = Callable[[str], ModelProvider]


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    run_service: RunService
    readiness_probe: ReadinessProbe
    dispose: Callable[[], Awaitable[None]]


@asynccontextmanager
async def application_services(
    settings: Settings,
    *,
    fixture_sources: Mapping[str, Path] | None = None,
    provider_factory: ProviderFactory | None = None,
) -> AsyncGenerator[ApplicationServices]:
    services = build_application_services(
        settings,
        fixture_sources=fixture_sources,
        provider_factory=provider_factory,
    )
    try:
        yield services
    finally:
        try:
            await services.run_service.shutdown()
        finally:
            await services.dispose()


def build_application_services(
    settings: Settings,
    *,
    fixture_sources: Mapping[str, Path] | None = None,
    provider_factory: ProviderFactory | None = None,
) -> ApplicationServices:
    workspace_root = _required_path(settings.workspace_root, "workspace_root")
    artifact_root = _required_path(settings.artifact_root, "artifact_root")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)

    def clock() -> datetime:
        return datetime.now(UTC)

    id_factory = uuid4
    handles = WorkspaceHandleStore()
    run_store = PostgresRunStore(sessions)
    event_store = PostgresEventStore(sessions)
    lease_store = PostgresLeaseStore(sessions)
    local_writer = LocalArtifactWriter(
        artifact_root=artifact_root,
        id_factory=id_factory,
        clock=clock,
    )
    artifact_store = PostgresArtifactStore(local_writer, sessions)
    execution_factory = _ExecutionFactory(
        settings=settings,
        fixture_sources=fixture_sources or {},
        provider_factory=provider_factory or _provider_factory_for(settings),
        run_store=run_store,
        event_store=event_store,
        artifact_store=artifact_store,
        handles=handles,
        workspace_root=workspace_root,
        clock=clock,
        id_factory=id_factory,
    )

    def recovery_factory(execution: RunExecution) -> RunRecoveryService:
        return RunRecoveryService(
            run_store=run_store,
            event_store=event_store,
            lease_store=lease_store,
            workspace_runtime=execution.workspace_runtime,
            artifact_store=artifact_store,
            loop=cast(ResumableLoop, execution.loop),
            clock=clock,
            id_factory=id_factory,
        )

    run_service = RunService(
        run_store=run_store,
        event_store=event_store,
        lease_store=lease_store,
        artifact_store=artifact_store,
        idempotency_store=PostgresIdempotencyStore(sessions),
        execution_factory=execution_factory,
        recovery_factory=recovery_factory,
        clock=clock,
        id_factory=id_factory,
    )
    readiness = _readiness_probe(settings, engine, sessions)
    return ApplicationServices(
        run_service=run_service,
        readiness_probe=readiness,
        dispose=engine.dispose,
    )


def create_api_app(
    settings: Settings | None = None,
    *,
    fixture_sources: Mapping[str, Path] | None = None,
    provider_factory: ProviderFactory | None = None,
):
    app_settings = settings or get_settings()
    sources = dict(fixture_sources or {})
    factory = provider_factory or _provider_factory_for(app_settings)
    profiles = configured_provider_profiles(app_settings)

    @asynccontextmanager
    async def lifespan(app: Any) -> AsyncGenerator[None]:
        async with application_services(
            app_settings,
            fixture_sources=sources,
            provider_factory=factory,
        ) as services:
            app.state.run_service = services.run_service
            app.state.readiness_probe = services.readiness_probe
            yield

    return create_app(
        app_settings,
        provider_profiles=profiles,
        lifespan=lifespan,
    )


class _ExecutionFactory:
    def __init__(
        self,
        *,
        settings: Settings,
        fixture_sources: Mapping[str, Path],
        provider_factory: ProviderFactory,
        run_store: PostgresRunStore,
        event_store: PostgresEventStore,
        artifact_store: ArtifactStore,
        handles: WorkspaceHandleStore,
        workspace_root: Path,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
    ) -> None:
        self._settings = settings
        self._fixture_sources = dict(fixture_sources)
        self._provider_factory = provider_factory
        self._run_store = run_store
        self._event_store = event_store
        self._artifact_store = artifact_store
        self._handles = handles
        self._workspace_root = workspace_root
        self._clock = clock
        self._id_factory = id_factory

    async def start(
        self,
        command: CreateRunCommand,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        repo_ref = repository_ref_for(command.repository)
        source = self._source_for_repo(repo_ref)
        workspaces = self._workspace_provider(repo_ref, source)
        workspace = await workspaces.create(
            WorkspaceSpec(
                repo_ref=repo_ref,
                base_commit=command.base_commit,
                allowed_paths=command.allowed_paths,
            )
        )
        loop = self._build_loop(
            workspaces=workspaces,
            provider_profile=command.provider_profile,
            cancellation=cancellation,
        )
        return RunExecution(
            workspace_ref=workspace,
            workspace_runtime=workspaces,
            loop=loop,
        )

    async def restore(
        self,
        run: AgentRun,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        source = self._source_for_repo(run.spec.repo_ref)
        workspaces = self._workspace_provider(run.spec.repo_ref, source)
        loop = self._build_loop(
            workspaces=workspaces,
            provider_profile=run.spec.provider_profile,
            cancellation=cancellation,
        )
        return RunExecution(
            workspace_ref=run.workspace_ref,
            workspace_runtime=workspaces,
            loop=loop,
        )

    def _workspace_provider(self, repo_ref: str, source: Path) -> LocalWorkspaceProvider:
        return LocalWorkspaceProvider(
            sources={repo_ref: source},
            workspace_root=self._workspace_root,
            handles=self._handles,
            clock=self._clock,
            id_factory=self._id_factory,
        )

    def _source_for_repo(self, repo_ref: str) -> Path:
        if repo_ref.startswith("local-path:"):
            relative = Path(repo_ref.removeprefix("local-path:"))
            if relative.is_absolute() or ".." in relative.parts:
                raise WorkspaceUnavailable("local repository path is not allowed")
            root = self._settings.allowed_workspace_root
            if root is None:
                raise WorkspaceUnavailable("allowed workspace root is not configured")
            root = root.resolve()
            source = (root / relative).resolve()
            if not source.is_relative_to(root):
                raise WorkspaceUnavailable("local repository path is not allowed")
            return source
        try:
            return self._fixture_sources[repo_ref]
        except KeyError:
            raise WorkspaceUnavailable("fixture repository is not registered") from None

    def _build_loop(
        self,
        *,
        workspaces: LocalWorkspaceProvider,
        provider_profile: str,
        cancellation: CancellationSignal,
    ) -> AgentLoop:
        artifacts = self._artifact_store
        sandbox = DockerSandboxProvider(
            handles=self._handles,
            artifacts=artifacts,
            image="repairpilot-sandbox:py314-v1",
            limits=SandboxLimits(
                cpu=1.0,
                memory_bytes=512 * 1024 * 1024,
                pids=64,
                max_file_bytes=1_048_576,
                max_open_files=128,
            ),
        )
        handlers = build_real_tool_handlers(
            read_tools=WorkspaceReadHandlers(self._handles),
            git_tools=WorkspaceGitHandlers(self._handles, artifacts),
            test_tools=WorkspaceTestHandlers(
                sandbox=sandbox,
                policy=TestCommandPolicy(),
            ),
        )
        return AgentLoop(
            provider=self._provider_factory(provider_profile),
            event_store=self._event_store,
            tool_registry=ToolRegistry(
                handlers=handlers,
                auto_enabled_tools=frozenset({"apply_patch", "run_tests"}),
            ),
            completion_validator=_validate_completion,
            clock=self._clock,
            id_factory=self._id_factory,
            context_builder=ContextBuilder(temperature=self._settings.model_temperature),
            summary_writer=_summary_writer(artifacts),
            checkpoint_writer=build_checkpoint_writer(
                event_store=self._event_store,
                run_store=self._run_store,
            ),
            cancellation=cancellation,
        )


def _summary_writer(artifacts: ArtifactStore) -> SummaryWriter:
    async def write(run: AgentRun, summary: str) -> UUID:
        reference = await artifacts.put(
            run.id,
            ArtifactKind.SUMMARY,
            "application/json",
            summary.encode("utf-8"),
        )
        return reference.artifact_id

    return write


async def _validate_completion(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run
    for observation in reversed(observations):
        if "exit_code" not in observation.structured_data:
            continue
        exit_code = observation.structured_data["exit_code"]
        if isinstance(exit_code, int):
            passed = exit_code == 0
            return CompletionValidation(
                passed=passed,
                summary="tests passed" if passed else "tests failed",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=TestStatus.PASSED if passed else TestStatus.FAILED,
            )
    return CompletionValidation(
        passed=False,
        summary="no test evidence",
        acceptance_kind=AcceptanceKind.TESTED,
        test_status=TestStatus.UNKNOWN,
    )


def _readiness_probe(
    settings: Settings,
    engine: AsyncEngine,
    sessions: async_sessionmaker[AsyncSession],
) -> ReadinessProbe:
    _ = sessions

    async def ready() -> bool:
        if (
            settings.database_url is None
            or settings.workspace_root is None
            or settings.artifact_root is None
        ):
            return False
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    return ready


def configured_provider_profiles(settings: Settings) -> frozenset[str]:
    configured = (
        settings.model_base_url is not None,
        settings.model_api_key is not None,
        settings.model_name is not None,
    )
    if not any(configured):
        return frozenset({"mock"})
    if not all(configured):
        missing = [
            name
            for name, present in zip(
                ("model_base_url", "model_api_key", "model_name"),
                configured,
                strict=True,
            )
            if not present
        ]
        raise ValueError(f"incomplete model configuration: {', '.join(missing)}")
    return frozenset({"mock", "openai-compatible"})


def provider_for_profile(settings: Settings, profile: str) -> ModelProvider:
    if profile == "mock":
        return ScriptedModelProvider(())
    if profile not in configured_provider_profiles(settings):
        raise ValueError("provider profile is not available")
    assert settings.model_base_url is not None
    assert settings.model_api_key is not None
    assert settings.model_name is not None
    return OpenAICompatibleProvider(
        base_url=settings.model_base_url,
        api_key=settings.model_api_key.get_secret_value(),
        model=settings.model_name,
        temperature=settings.model_temperature,
        thinking=settings.model_thinking,
        json_mode=settings.model_json_mode,
        timeout_seconds=settings.model_timeout_seconds,
        input_cost_per_million_usd=settings.model_input_cost_per_million_usd,
        output_cost_per_million_usd=settings.model_output_cost_per_million_usd,
    )


def _provider_factory_for(settings: Settings) -> ProviderFactory:
    def factory(profile: str) -> ModelProvider:
        return provider_for_profile(settings, profile)

    return factory


def _required_path(value: Path | None, name: str) -> Path:
    if value is None:
        raise ValueError(f"{name} is required")
    return value.resolve()
