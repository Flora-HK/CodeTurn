import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.enums import ArtifactKind

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000301")
RUN_ID = UUID("00000000-0000-4000-8000-000000000302")
ARTIFACT_ID = UUID("00000000-0000-4000-8000-000000000303")


def writer_for(
    tmp_path: Path,
    *,
    max_bytes: int = 4_194_304,
) -> tuple[LocalArtifactWriter, Path]:
    repo = tmp_path / "repo"
    artifacts = tmp_path / "artifacts"
    repo.mkdir()
    artifacts.mkdir()
    handles = WorkspaceHandleStore()
    handles.add(
        WorkspaceHandle(
            workspace_id=WORKSPACE_ID,
            repo_root=repo,
            artifacts_root=artifacts,
        )
    )
    writer = LocalArtifactWriter(
        handles=handles,
        id_factory=lambda: ARTIFACT_ID,
        clock=lambda: NOW,
        max_bytes=max_bytes,
    )
    return writer, artifacts


def test_artifact_stores_hashed_content_outside_workspace(tmp_path: Path) -> None:
    writer, artifacts = writer_for(tmp_path)
    content = b"first line\nsecond line\n"

    stored = writer.write(
        WORKSPACE_ID,
        RUN_ID,
        ArtifactKind.TEST_LOG,
        "text/plain",
        content,
    )

    assert stored.ref.artifact_id == ARTIFACT_ID
    assert stored.ref.run_id == RUN_ID
    assert stored.ref.kind is ArtifactKind.TEST_LOG
    assert stored.ref.media_type == "text/plain"
    assert stored.ref.size_bytes == len(content)
    assert stored.ref.sha256 == hashlib.sha256(content).hexdigest()
    assert stored.ref.created_at == NOW
    assert stored.truncated is False
    assert (artifacts / f"{ARTIFACT_ID}.bin").read_bytes() == content
    assert not (tmp_path / "repo" / f"{ARTIFACT_ID}.bin").exists()


def test_artifact_oversize_is_truncated_and_marked(tmp_path: Path) -> None:
    writer, artifacts = writer_for(tmp_path, max_bytes=4)

    stored = writer.write(
        WORKSPACE_ID,
        RUN_ID,
        ArtifactKind.TOOL_OUTPUT,
        "text/plain",
        b"abcdef",
    )

    assert stored.truncated is True
    assert stored.ref.size_bytes == 4
    assert stored.ref.sha256 == hashlib.sha256(b"abcd").hexdigest()
    assert (artifacts / f"{ARTIFACT_ID}.bin").read_bytes() == b"abcd"


def test_artifact_ids_and_storage_refs_do_not_expose_workspace_root(
    tmp_path: Path,
) -> None:
    writer, _ = writer_for(tmp_path)
    stored = writer.write(
        WORKSPACE_ID,
        RUN_ID,
        ArtifactKind.DIFF,
        "text/plain",
        b"diff\n",
    )

    assert str(tmp_path) not in stored.ref.storage_ref
    assert "\\" not in stored.ref.storage_ref
    assert stored.ref.storage_ref == f"{ARTIFACT_ID}.bin"
