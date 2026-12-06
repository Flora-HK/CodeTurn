import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.tools.repository import WorkspaceRepositorySearchHandler
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.decision import CallToolDecision
from codeturn.domain.enums import ArtifactKind, ToolCallStatus
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceRef
from codeturn.runtime.tools.registry import ToolRuntime

NOW = datetime(2026, 12, 5, 16, tzinfo=UTC)
WORKSPACE_ID = UUID(int=1201)
SESSION_ID = UUID(int=1202)
TURN_ID = UUID(int=1203)


class Embeddings:
    async def embed_documents(self, model, texts, *, timeout_seconds, prefix=""):
        _ = model, timeout_seconds, prefix
        dimension = 768 if model.startswith("jinaai/") else 1024
        return tuple((1.0,) * dimension for _ in texts)

    async def embed_query(self, model, query, *, timeout_seconds):
        _ = query, timeout_seconds
        return (1.0,) * (768 if model.startswith("jinaai/") else 1024)

    async def warmup(self, model, *, timeout_seconds):
        _ = model, timeout_seconds


class Artifacts:
    def __init__(self) -> None:
        self.items = []

    async def put(self, *, session_id, turn_id, kind, media_type, content):
        from codeturn.domain.artifacts import ArtifactRef

        artifact_id = UUID(int=1300 + len(self.items))
        reference = ArtifactRef(
            artifact_id=artifact_id,
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=__import__("hashlib").sha256(content).hexdigest(),
            storage_ref=f"{artifact_id.hex}.json",
            created_at=NOW,
        )
        self.items.append((reference, content))
        return reference

    async def get(self, artifact):
        return next(content for reference, content in self.items if reference == artifact)

    async def list(self, session_id):
        return tuple(reference for reference, _ in self.items if reference.session_id == session_id)


def scenario(
    tmp_path: Path,
) -> tuple[ToolRuntime, ToolExecutionScope, Artifacts]:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "src" / "service.py").write_text(
        "def search_service() -> str:\n    return 'repository evidence'\n",
        encoding="utf-8",
    )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    workspace = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="2" * 40,
        created_at=NOW,
    )
    artifacts = Artifacts()
    index = LocalRepositoryIndex(
        index_root=tmp_path / "indexes",
        handles=handles,
        embedding_provider=Embeddings(),
    )
    handler = WorkspaceRepositorySearchHandler(
        handles=handles,
        index=index,
        artifacts=artifacts,
    )
    runtime = ToolRuntime(handlers={"search_repository": handler.search_repository})
    scope = ToolExecutionScope(
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        tool_call_id=UUID(int=1204),
        workspace_ref=workspace,
    )
    return runtime, scope, artifacts


def test_search_repository_tool_is_allow_read_and_returns_evidence_artifact(
    tmp_path: Path,
) -> None:
    runtime, scope, artifacts = scenario(tmp_path)
    prepared = runtime.prepare(
        CallToolDecision(
            tool_name="search_repository",
            arguments={"query": "repository evidence", "limit": 5},
            reason="Find implementation evidence",
        ),
        scope,
    )

    observation = asyncio.run(runtime.execute(prepared, scope))

    assert prepared.risk.value == "READ"
    assert prepared.decision.value == "ALLOW"
    assert observation.status is ToolCallStatus.SUCCEEDED
    assert observation.structured_data["hits"][0]["path"] == "src/service.py"
    assert observation.artifact_refs
    assert {reference.kind for reference, _content in artifacts.items} == {
        ArtifactKind.REPOSITORY_INDEX,
        ArtifactKind.REPOSITORY_MAP,
        ArtifactKind.SEARCH_EVIDENCE,
    }


def test_search_repository_tool_rejects_path_escape(tmp_path: Path) -> None:
    runtime, scope, _artifacts = scenario(tmp_path)
    prepared = runtime.prepare(
        CallToolDecision(
            tool_name="search_repository",
            arguments={"query": "secret", "paths": ["../outside"]},
            reason="Attempt escaped path",
        ),
        scope,
    )

    observation = asyncio.run(runtime.execute(prepared, scope))

    assert observation.status is ToolCallStatus.FAILED
    assert observation.error_code is not None
    assert observation.error_code.value == "WORKSPACE_ESCAPE"
    assert json.dumps(observation.structured_data) == "{}"
