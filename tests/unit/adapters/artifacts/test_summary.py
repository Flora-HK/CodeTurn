import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.artifacts.local import LocalArtifactWriter, StoredArtifact
from repairpilot.adapters.artifacts.summary import build_summary_writer
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
ARTIFACT_ID = UUID("00000000-0000-4000-8000-000000001001")


def writer_for(tmp_path: Path) -> LocalArtifactWriter:
    artifacts = tmp_path / "artifacts"
    return LocalArtifactWriter(
        artifact_root=artifacts,
        id_factory=lambda: ARTIFACT_ID,
        clock=lambda: NOW,
    )


def test_summary_writer_uses_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifacts = writer_for(tmp_path)
    calls: list[tuple[UUID, ArtifactKind, str, bytes]] = []
    original = artifacts.write

    def record_write(
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> StoredArtifact:
        calls.append((run_id, kind, media_type, content))
        return original(run_id, kind, media_type, content)

    monkeypatch.setattr(artifacts, "write", record_write)
    run = make_run()
    artifact_id = asyncio.run(build_summary_writer(artifacts)(run, '{"task":"fix"}'))

    assert calls == [
        (
            run.id,
            ArtifactKind.SUMMARY,
            "application/json",
            b'{"task":"fix"}',
        )
    ]
    assert artifact_id == ARTIFACT_ID
    assert (
        tmp_path / "artifacts" / str(run.id) / f"{ARTIFACT_ID}.bin"
    ).read_bytes() == b'{"task":"fix"}'


def test_summary_writer_returns_artifact_id_not_storage_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifacts = writer_for(tmp_path)
    reference = ArtifactRef(
        artifact_id=ARTIFACT_ID,
        run_id=make_run().id,
        kind=ArtifactKind.SUMMARY,
        media_type="application/json",
        size_bytes=2,
        sha256="a" * 64,
        storage_ref="sensitive/storage/path.json",
        created_at=NOW,
    )

    def fake_write(
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> StoredArtifact:
        _ = run_id, kind, media_type, content
        return StoredArtifact(ref=reference, truncated=False)

    monkeypatch.setattr(artifacts, "write", fake_write)

    result = asyncio.run(build_summary_writer(artifacts)(make_run(), "{}"))
    assert result == ARTIFACT_ID
    assert str(result) != reference.storage_ref


def test_summary_writer_propagates_artifact_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifacts = writer_for(tmp_path)

    def fail(*args: object, **kwargs: object) -> StoredArtifact:
        _ = args, kwargs
        raise RuntimeError("artifact storage failed")

    monkeypatch.setattr(artifacts, "write", fail)
    with pytest.raises(RuntimeError, match="artifact storage failed"):
        asyncio.run(build_summary_writer(artifacts)(make_run(), "{}"))
