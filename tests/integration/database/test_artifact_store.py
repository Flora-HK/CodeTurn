from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.database.artifact_store import PostgresArtifactStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.enums import ArtifactKind
from tests.support.factories import make_run

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
ARTIFACT_ID = UUID(int=3_301)


def test_artifact_content_and_metadata_round_trip(
    tmp_path: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        handles = artifact_handles(tmp_path, run.workspace_ref.workspace_id)
        writer = LocalArtifactWriter(
            handles=handles,
            id_factory=lambda: ARTIFACT_ID,
            clock=lambda: NOW,
        )
        store = PostgresArtifactStore(writer, session_factory)
        reference = await store.put(
            run.id,
            ArtifactKind.SUMMARY,
            "application/json",
            b'{"task":"fix"}',
        )

        assert await store.get(reference) == b'{"task":"fix"}'
        assert await store.list(run.id) == (reference,)

    import asyncio

    asyncio.run(scenario())


def test_artifact_hash_mismatch_is_rejected(
    tmp_path: Path,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        handles = artifact_handles(tmp_path, run.workspace_ref.workspace_id)
        writer = LocalArtifactWriter(
            handles=handles,
            id_factory=lambda: ARTIFACT_ID,
            clock=lambda: NOW,
        )
        store = PostgresArtifactStore(writer, session_factory)
        reference = await store.put(
            run.id,
            ArtifactKind.SUMMARY,
            "application/json",
            b"correct",
        )
        (
            handles.get(run.workspace_ref.workspace_id).artifacts_root / f"{ARTIFACT_ID}.bin"
        ).write_bytes(b"tampered")

        with pytest.raises(ValueError, match="artifact integrity"):
            await store.get(reference)

    import asyncio

    asyncio.run(scenario())


def artifact_handles(tmp_path: Path, workspace_id: UUID) -> WorkspaceHandleStore:
    repo = tmp_path / "repo"
    artifacts = tmp_path / "artifacts"
    repo.mkdir()
    artifacts.mkdir()
    handles = WorkspaceHandleStore()
    handles.add(
        WorkspaceHandle(
            workspace_id=workspace_id,
            repo_root=repo,
            artifacts_root=artifacts,
        )
    )
    return handles
