import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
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
        handles: WorkspaceHandleStore,
        id_factory: Callable[[], UUID],
        clock: Callable[[], datetime],
        max_bytes: int = 4_194_304,
    ) -> None:
        if max_bytes <= 0:
            raise ValueError("artifact size limit must be positive")
        self._handles = handles
        self._id_factory = id_factory
        self._clock = clock
        self._max_bytes = max_bytes

    def write(
        self,
        workspace_id: UUID,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> StoredArtifact:
        handle = self._handles.get(workspace_id)
        truncated = len(content) > self._max_bytes
        stored_content = content[: self._max_bytes]
        artifact_id = self._id_factory()
        storage_name = f"{artifact_id}.bin"
        destination = handle.artifacts_root / storage_name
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

    def read(self, workspace_id: UUID, artifact: ArtifactRef) -> bytes:
        handle = self._handles.get(workspace_id)
        path = handle.artifacts_root / artifact.storage_ref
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
