import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind
from codeturn.evaluation.models import GraderResult


class MemoryArtifactStore:
    def __init__(self) -> None:
        self.items: list[tuple[ArtifactRef, bytes]] = []
        self._counter = 0

    async def put(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        self._counter += 1
        artifact = ArtifactRef(
            artifact_id=UUID(int=30_000 + self._counter),
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=f"{self._counter}.bin",
            created_at=datetime.now(UTC),
        )
        self.items.append((artifact, content))
        return artifact

    async def get(self, artifact: ArtifactRef) -> bytes:
        return next(content for reference, content in self.items if reference == artifact)

    async def list(self, session_id: UUID) -> tuple[ArtifactRef, ...]:
        return tuple(reference for reference, _ in self.items if reference.session_id == session_id)


@dataclass(frozen=True, slots=True)
class EvaluationCaseResult:
    task_id: str
    baseline: str
    completed: bool
    test_passed: bool
    patch_applied: bool
    changed_files_correct: bool
    model_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    duration_ms: int
    session_id: str = ""
    turn_id: str = ""
    workspace_id: str = ""
    status: str = ""
    failure_code: str | None = None
    events: tuple[dict[str, Any], ...] = ()
    artifact_ids: tuple[str, ...] = ()
    changed_paths: tuple[str, ...] = ()
    workspace_diff: str = ""
    source_repo_unchanged: bool = True
    grader_results: tuple[GraderResult, ...] = ()


def map_action(action: dict[str, object]) -> dict[str, object]:
    if action["type"] == "TOOL_CALL":
        return {
            "type": "CALL_TOOL",
            "schema_version": "codeturn-v1",
            "tool_name": action["tool_name"],
            "arguments": action["arguments"],
            "reason": action["reason"],
        }
    return {
        "type": "RESPOND",
        "schema_version": "codeturn-v1",
        "content": str(action.get("summary", "Evaluation finished.")),
    }
