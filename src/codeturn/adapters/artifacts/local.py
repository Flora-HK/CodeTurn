import hashlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from uuid import UUID

from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind


class LocalArtifactWriter:
    def __init__(
        self,
        *,
        artifact_root: Path,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
    ) -> None:
        self._root = artifact_root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._id_factory = id_factory

    def write(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        if len(content) > 4 * 1024 * 1024:
            raise ValueError("artifact exceeds size limit")
        artifact_id = self._id_factory()
        storage_ref = f"{artifact_id.hex}.bin"
        directory = self._root / str(session_id)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / storage_ref
        path.write_bytes(content)
        return ArtifactRef(
            artifact_id=artifact_id,
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=storage_ref,
            created_at=self._clock(),
        )

    def read(self, artifact: ArtifactRef) -> bytes:
        path = self._root / str(artifact.session_id) / artifact.storage_ref
        return path.read_bytes()

    def remove(self, artifact: ArtifactRef) -> None:
        path = self._root / str(artifact.session_id) / artifact.storage_ref
        path.unlink(missing_ok=True)
