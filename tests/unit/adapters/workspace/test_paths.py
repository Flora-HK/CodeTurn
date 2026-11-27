import os
from pathlib import Path

import pytest

from repairpilot.adapters.workspace.paths import WorkspacePathGuard
from repairpilot.domain.errors import WorkspaceEscape


def test_relative_path_resolves_inside_root(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    target = tmp_path / "src" / "value.py"
    target.write_text("value = 1\n", encoding="utf-8")
    guard = WorkspacePathGuard(tmp_path)

    assert guard.resolve_file("src/value.py") == target.resolve()
    assert guard.resolve_directory("src") == (tmp_path / "src").resolve()
    assert guard.resolve_for_write("src/new.py") == (tmp_path / "src" / "new.py").resolve()
    assert guard.relative(target) == "src/value.py"


@pytest.mark.parametrize(
    "value",
    [
        "",
        ".",
        "..",
        "../outside.py",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "\\\\server\\share\\file.py",
        "src\\value.py",
        "src/value.py\x00",
        "src/value.py:stream",
    ],
)
def test_absolute_drive_unc_parent_and_nul_paths_are_rejected(
    tmp_path: Path,
    value: str,
) -> None:
    guard = WorkspacePathGuard(tmp_path)
    with pytest.raises(WorkspaceEscape):
        guard.resolve_for_write(value)


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("secret\n", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    link = root / "linked"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are unavailable in this environment")

    guard = WorkspacePathGuard(root)
    with pytest.raises(WorkspaceEscape):
        guard.resolve_file("linked/secret.py")


@pytest.mark.parametrize(
    "value",
    [
        ".git/config",
        ".repairpilot/state.json",
        ".env",
        "src/.env",
        "secrets/id_rsa",
        ".github/workflows/ci.yml",
    ],
)
def test_hidden_and_sensitive_paths_are_denied(tmp_path: Path, value: str) -> None:
    guard = WorkspacePathGuard(tmp_path)
    with pytest.raises(WorkspaceEscape) as escape:
        guard.resolve_for_write(value)
    assert str(tmp_path.resolve()) not in str(escape.value)


def test_allowed_paths_limit_reads_and_writes(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "inside.py").write_text("inside\n", encoding="utf-8")
    (tmp_path / "outside.py").write_text("outside\n", encoding="utf-8")
    guard = WorkspacePathGuard(tmp_path, ("src",))

    assert guard.resolve_file("src/inside.py").name == "inside.py"
    assert guard.resolve_for_write("src/new.py").name == "new.py"
    with pytest.raises(WorkspaceEscape):
        guard.resolve_file("outside.py")
    with pytest.raises(WorkspaceEscape):
        guard.resolve_for_write("other/new.py")


@pytest.mark.parametrize(
    "pattern",
    [
        "*.py",
        "src/**/*.py",
        "**/*.py",
    ],
)
def test_glob_accepts_workspace_relative_patterns(tmp_path: Path, pattern: str) -> None:
    assert WorkspacePathGuard(tmp_path).validate_glob(pattern) == pattern


@pytest.mark.parametrize(
    "pattern",
    [
        "",
        "../*.py",
        "/src/*.py",
        "C:\\src\\*.py",
        "src\\*.py",
        ".git/*",
        "**/.env",
        "src/**/.secret",
    ],
)
def test_glob_cannot_escape_or_target_hidden_metadata(
    tmp_path: Path,
    pattern: str,
) -> None:
    with pytest.raises(WorkspaceEscape):
        WorkspacePathGuard(tmp_path).validate_glob(pattern)
