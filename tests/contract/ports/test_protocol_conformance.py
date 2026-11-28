from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.ports.sandbox import SandboxProvider
from repairpilot.ports.workspace_runtime import WorkspaceRuntime


class FakeModelProvider:
    async def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content=request.messages[0].content,
            input_tokens=1,
            output_tokens=1,
        )


class FakeWorkspaceRuntime:
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        raise NotImplementedError

    async def destroy(self, workspace: WorkspaceRef) -> None:
        _ = workspace

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        return workspace


class FakeSandboxProvider:
    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        _ = workspace, run_id, command, timeout_seconds, max_output_bytes
        raise NotImplementedError


class FakeEventStore:
    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None:
        _ = event, expected_last_sequence

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        _ = run_id, after_sequence, limit
        return ()

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        _ = run_id
        return None

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        _ = checkpoint


def test_fake_adapters_match_minimal_port_shapes() -> None:
    assert isinstance(FakeModelProvider(), ModelProvider)
    assert isinstance(FakeWorkspaceRuntime(), WorkspaceRuntime)
    assert isinstance(FakeSandboxProvider(), SandboxProvider)
    assert isinstance(FakeEventStore(), EventStore)
