from datetime import datetime
from uuid import UUID

from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind, RunStatus
from repairpilot.domain.lease import RunLease
from repairpilot.domain.run import AgentRun
from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.ports.lease_store import LeaseStore
from repairpilot.ports.run_store import RunCursor, RunPage, RunStore
from repairpilot.ports.workspace_runtime import WorkspaceRuntime


class FakeRunStore:
    async def save(self, run: AgentRun, *, expected_version: int | None) -> None:
        _ = run, expected_version

    async def get(self, run_id: UUID) -> AgentRun | None:
        _ = run_id
        return None

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage:
        _ = status, limit, cursor
        return RunPage(items=(), next_cursor=None)


class FakeLeaseStore:
    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> RunLease | None:
        _ = run_id, owner_id, now, ttl_seconds
        return None

    async def renew(
        self,
        lease: RunLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        _ = lease, now, ttl_seconds
        return False

    async def release(self, lease: RunLease) -> None:
        _ = lease


class FakeArtifactStore:
    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        _ = run_id, kind, media_type, content
        raise NotImplementedError

    async def get(self, artifact: ArtifactRef) -> bytes:
        _ = artifact
        return b""

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        _ = run_id
        return ()


class FakeWorkspaceRuntime:
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        _ = spec
        raise NotImplementedError

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        return workspace

    async def destroy(self, workspace: WorkspaceRef) -> None:
        _ = workspace


def test_persistence_port_fakes_conform_to_protocols() -> None:
    assert isinstance(FakeRunStore(), RunStore)
    assert isinstance(FakeLeaseStore(), LeaseStore)
    assert isinstance(FakeArtifactStore(), ArtifactStore)
    assert isinstance(FakeWorkspaceRuntime(), WorkspaceRuntime)
