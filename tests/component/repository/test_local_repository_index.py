from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.cache import RepositoryIndexDecision
from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 13, tzinfo=UTC)
WORKSPACE_ID = UUID(int=901)


def repository(tmp_path: Path) -> tuple[LocalRepositoryIndex, WorkspaceRef]:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "src" / "parser.py").write_text(
        "def parse_config(path: str) -> dict[str, str]:\n"
        "    \"\"\"Load parser configuration.\"\"\"\n"
        "    return {'path': path}\n",
        encoding="utf-8",
    )
    (root / "src" / "service.py").write_text(
        "def run_service() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="e" * 40,
        created_at=NOW,
    )
    index = LocalRepositoryIndex(index_root=tmp_path / "indexes", handles=handles)
    return index, reference


def test_index_reuses_then_incrementally_refreshes_changed_and_removed_files(
    tmp_path: Path,
) -> None:
    index, reference = repository(tmp_path)

    first = index.ensure(reference)
    reused = index.ensure(reference)
    (tmp_path / "repository" / "src" / "service.py").write_text(
        "def run_service() -> int:\n    return 2\n",
        encoding="utf-8",
    )
    changed = index.ensure(reference)
    (tmp_path / "repository" / "src" / "parser.py").unlink()
    removed = index.ensure(reference)
    hits = index.search(reference, "parse_config", limit=5)

    assert first.decision is RepositoryIndexDecision.REBUILD
    assert reused.decision is RepositoryIndexDecision.REUSE
    assert changed.decision is RepositoryIndexDecision.INCREMENTAL
    assert removed.decision is RepositoryIndexDecision.INCREMENTAL
    assert changed.metadata.manifest_sha256 != first.metadata.manifest_sha256
    assert hits == ()


def test_corrupt_index_is_rebuilt_and_returns_traceable_line_references(
    tmp_path: Path,
) -> None:
    index, reference = repository(tmp_path)
    first = index.ensure(reference)
    database = index.database_path(WORKSPACE_ID)
    database.write_bytes(b"not a sqlite database")

    rebuilt = index.ensure(reference)
    hits = index.search(reference, "parser configuration", limit=5)

    assert rebuilt.decision is RepositoryIndexDecision.REBUILD
    assert rebuilt.metadata.index_id == first.metadata.index_id
    assert hits
    assert hits[0].path == "src/parser.py"
    assert hits[0].start_line == 1
    assert hits[0].end_line == 3
    assert hits[0].symbol == "parse_config"


def test_concurrent_builders_share_one_consistent_index(tmp_path: Path) -> None:
    index, reference = repository(tmp_path)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = tuple(executor.map(lambda _value: index.ensure(reference), range(2)))

    assert {result.metadata.index_id for result in results} == {
        results[0].metadata.index_id
    }
    assert {result.decision for result in results} == {
        RepositoryIndexDecision.REBUILD,
        RepositoryIndexDecision.REUSE,
    }
    assert index.search(reference, "run_service", limit=5)
