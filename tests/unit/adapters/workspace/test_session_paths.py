import os
from pathlib import Path

import pytest

from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.errors import WorkspaceEscape


def test_rejects_absolute_unc_windows_drive_ads_and_traversal(tmp_path: Path) -> None:
    guard = WorkspacePathGuard(tmp_path)
    for value in (
        "/etc/passwd",
        "\\\\server\\share\\file.py",
        "C:/repo/file.py",
        "src/file.py:secret",
        "../outside.py",
    ):
        with pytest.raises(WorkspaceEscape):
            guard.resolve_for_write(value)


def test_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "secret.py"
    target.write_text("secret", encoding="utf-8")
    link = root / "escape.py"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable")

    guard = WorkspacePathGuard(root)
    with pytest.raises(WorkspaceEscape):
        guard.resolve_file("escape.py")
