import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind


@dataclass(frozen=True, slots=True)
class StoredArtifact:
    ref: ArtifactRef
    truncated: bool


class LocalArtifactWriter:
    def __init__(
        self,
        *,
        artifact_root: Path,
        id_factory: Callable[[], UUID],
        clock: Callable[[], datetime],
        max_bytes: int = 4_194_304,
    ) -> None:
        if max_bytes <= 0:
            raise ValueError("artifact size limit must be positive")
        self._artifact_root = artifact_root.resolve()
        self._artifact_root.mkdir(parents=True, exist_ok=True)
        self._id_factory = id_factory
        self._clock = clock
        self._max_bytes = max_bytes

    def write(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> StoredArtifact:
        truncated = len(content) > self._max_bytes
        stored_content = content[: self._max_bytes]
        artifact_id = self._id_factory()
        storage_name = f"{artifact_id}.bin"
        run_root = self._artifact_root / str(run_id)
        run_root.mkdir(parents=True, exist_ok=True)
        destination = run_root / storage_name
        if destination.exists():
            raise RuntimeError("artifact identifier already exists")
        destination.write_bytes(stored_content)
        reference = ArtifactRef(
            artifact_id=artifact_id,
            run_id=run_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(stored_content),
            sha256=hashlib.sha256(stored_content).hexdigest(),
            storage_ref=storage_name,
            created_at=self._clock(),
        )
        return StoredArtifact(ref=reference, truncated=truncated)

    def read(self, run_id: UUID, artifact: ArtifactRef) -> bytes:
        if artifact.run_id != run_id:
            raise ValueError("artifact does not belong to run")
        storage_name = Path(artifact.storage_ref)
        if storage_name.name != artifact.storage_ref or not artifact.storage_ref:
            raise ValueError("artifact storage reference is invalid")
        path = self._artifact_root / str(run_id) / storage_name
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise ValueError("artifact content is unavailable") from exc
        if (
            len(content) != artifact.size_bytes
            or hashlib.sha256(content).hexdigest() != artifact.sha256
        ):
            raise ValueError("artifact integrity check failed")
        return content


class LocalArtifactStore:
    def __init__(self, writer: LocalArtifactWriter) -> None:
        self._writer = writer
        self._refs: list[ArtifactRef] = []

    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        reference = self._writer.write(run_id, kind, media_type, content).ref
        self._refs.append(reference)
        return reference

    async def get(self, artifact: ArtifactRef) -> bytes:
        return self._writer.read(artifact.run_id, artifact)

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        return tuple(reference for reference in self._refs if reference.run_id == run_id)
