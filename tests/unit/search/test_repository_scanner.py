import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from codeturn.adapters.search.scanner import RepositoryScanConfig, RepositoryScanner
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 10, tzinfo=UTC)
WORKSPACE_ID = UUID(int=501)


def workspace(tmp_path: Path) -> tuple[RepositoryScanner, WorkspaceRef]:
    root = tmp_path / "repository"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "service.py").write_text(
        "class Service:\n    def run(self) -> int:\n        return 1\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Service\n\nDocumentation.\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_service.py").write_text(
        "def test_run() -> None:\n    assert True\n",
        encoding="utf-8",
    )
    (root / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
    (root / ".hidden.py").write_text("SECRET = True\n", encoding="utf-8")
    (root / "credentials.json").write_text('{"token":"secret"}\n', encoding="utf-8")
    (root / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    (root / "vendor").mkdir()
    (root / "vendor" / "library.py").write_text("LIBRARY = True\n", encoding="utf-8")
    (root / "generated").mkdir()
    (root / "generated" / "api.py").write_text("GENERATED = True\n", encoding="utf-8")
    (root / "notes.bin").write_bytes(b"text\x00binary")

    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(workspace_id=WORKSPACE_ID, repo_root=root, temp_root=tmp_path))
    scanner = RepositoryScanner(handles, config=RepositoryScanConfig(max_files=100))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="a" * 40,
        created_at=NOW,
    )
    return scanner, reference


def test_scan_keeps_safe_source_and_records_exclusions_deterministically(
    tmp_path: Path,
) -> None:
    scanner, reference = workspace(tmp_path)

    first = scanner.scan(reference)
    second = scanner.scan(reference)

    assert [item.path for item in first.files] == [
        "README.md",
        "src/service.py",
        "tests/test_service.py",
    ]
    assert first.files[1].language == "python"
    assert first.files[2].is_test
    assert first.manifest_sha256 == second.manifest_sha256
    assert first.excluded_by_reason["hidden"] >= 2
    assert first.excluded_by_reason["sensitive"] >= 2
    assert first.excluded_by_reason["directory"] >= 2
    assert first.excluded_by_reason["binary"] >= 2


def test_scan_skips_symlink_that_points_outside_workspace(tmp_path: Path) -> None:
    scanner, reference = workspace(tmp_path)
    root = tmp_path / "repository"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "outside.py").write_text("OUTSIDE = True\n", encoding="utf-8")
    try:
        os.symlink(outside, root / "linked", target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("symbolic link creation is unavailable")
        result = subprocess.run(
            ("cmd", "/c", "mklink", "/J", str(root / "linked"), str(outside)),
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip("symbolic link and junction creation are unavailable")

    manifest = scanner.scan(reference)

    assert "linked/outside.py" not in {item.path for item in manifest.files}
    assert manifest.excluded_by_reason["symlink"] == 1


def test_scan_truncates_at_file_limit_without_reading_secret_content(
    tmp_path: Path,
) -> None:
    _, reference = workspace(tmp_path)
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, tmp_path / "repository", tmp_path))
    limited = RepositoryScanner(
        handles,
        config=RepositoryScanConfig(max_files=2),
    )

    manifest = limited.scan(reference)

    assert len(manifest.files) == 2
    assert manifest.truncated
    assert all(item.path not in {".env", "credentials.json"} for item in manifest.files)


def test_scan_can_exclude_evaluation_and_documentation_roots(
    tmp_path: Path,
) -> None:
    _, reference = workspace(tmp_path)
    root = tmp_path / "repository"
    (root / "docs").mkdir()
    (root / "docs" / "leak.md").write_text("# query text\n", encoding="utf-8")
    (root / "evaluation").mkdir()
    (root / "evaluation" / "suite.json").write_text("{}", encoding="utf-8")
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    scanner = RepositoryScanner(
        handles,
        config=RepositoryScanConfig(
            excluded_directories=("docs", "evaluation"),
        ),
    )

    manifest = scanner.scan(reference)

    assert "docs/leak.md" not in {item.path for item in manifest.files}
    assert "evaluation/suite.json" not in {item.path for item in manifest.files}
    assert manifest.excluded_by_reason["directory"] >= 2
