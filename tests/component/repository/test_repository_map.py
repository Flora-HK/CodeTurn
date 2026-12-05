import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.chunker import RepositoryChunker
from codeturn.adapters.search.map import RepositoryMapBuilder
from codeturn.adapters.search.scanner import RepositoryScanConfig, RepositoryScanner
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.application.repository_index_service import RepositoryMapPublisher
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 11, tzinfo=UTC)
SESSION_ID = UUID(int=601)
TURN_ID = UUID(int=602)
WORKSPACE_ID = UUID(int=603)


class MemoryArtifacts:
    def __init__(self) -> None:
        self.items: list[tuple[ArtifactRef, bytes]] = []

    async def put(self, *, session_id, turn_id, kind, media_type, content):
        reference = ArtifactRef(
            artifact_id=UUID(int=700 + len(self.items)),
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=f"{len(self.items)}.json",
            created_at=NOW,
        )
        self.items.append((reference, content))
        return reference

    async def get(self, artifact):
        return next(content for reference, content in self.items if reference == artifact)

    async def list(self, session_id):
        return tuple(reference for reference, _ in self.items if reference.session_id == session_id)


def test_repository_map_is_bounded_structured_and_published_as_artifact(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "search.py").write_text(
        "from pathlib import Path\n"
        "\n"
        "class SearchService:\n"
        "    def run(self) -> int:\n"
        "        return 1\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_search.py").write_text(
        "from src.search import SearchService\n"
        "\n"
        "def test_run() -> None:\n"
        "    assert SearchService().run() == 1\n",
        encoding="utf-8",
    )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="b" * 40,
        created_at=NOW,
    )
    scan = RepositoryScanner(handles, config=RepositoryScanConfig()).scan(reference)
    chunker = RepositoryChunker()
    chunks = tuple(
        chunk
        for file in scan.files
        for chunk in chunker.chunk_file(
            file.path,
            file.language,
            (root / file.path).read_text(encoding="utf-8"),
        )
    )
    repository_map = RepositoryMapBuilder(max_tokens=1_500).build(reference, scan, chunks)

    assert [file.path for file in repository_map.files] == [
        "src/search.py",
        "tests/test_search.py",
    ]
    assert repository_map.files[0].imports == ("pathlib.Path",)
    assert {"SearchService", "SearchService.run"} <= {
        symbol.name for symbol in repository_map.files[0].symbols
    }
    assert repository_map.files[0].related_tests == ("tests/test_search.py",)

    artifacts = MemoryArtifacts()
    publisher = RepositoryMapPublisher(artifacts)
    artifact = asyncio.run(
        publisher.publish(
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            repository_map=repository_map,
        )
    )
    payload = json.loads(asyncio.run(artifacts.get(artifact)))

    assert artifact.kind is ArtifactKind.REPOSITORY_MAP
    assert artifact.media_type == "application/vnd.codeturn.repository-map+json"
    assert payload["index_id"] == repository_map.index_id
    assert "content" not in json.dumps(payload)


def test_repository_map_truncates_in_stable_path_order_and_reports_it(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    for name in ("zeta.py", "alpha.py", "middle.py"):
        (root / "src" / name).write_text(
            f"def {name.removesuffix('.py')}() -> None:\n    pass\n",
            encoding="utf-8",
        )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="c" * 40,
        created_at=NOW,
    )
    scan = RepositoryScanner(handles, config=RepositoryScanConfig()).scan(reference)
    chunker = RepositoryChunker()
    chunks = tuple(
        chunk
        for file in scan.files
        for chunk in chunker.chunk_file(
            file.path,
            file.language,
            (root / file.path).read_text(encoding="utf-8"),
        )
    )

    repository_map = RepositoryMapBuilder(max_tokens=20).build(reference, scan, chunks)

    assert [file.path for file in repository_map.files] == [
        "src/alpha.py",
        "src/middle.py",
    ]
    assert repository_map.truncated
    assert repository_map.omitted_files == 1
    assert repository_map.estimated_tokens <= 20
