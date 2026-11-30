import subprocess
from pathlib import Path

import pytest

from codeturn.adapters.workspace.folder_picker import repository_relative_path


def test_repository_relative_path_requires_git_root_inside_allowed_root(
    tmp_path: Path,
) -> None:
    root = tmp_path / "projects"
    repo = root / "demo"
    repo.mkdir(parents=True)
    subprocess.run(
        ("git", "init", "-b", "main"),
        cwd=repo,
        check=True,
        capture_output=True,
    )

    assert repository_relative_path(repo, root) == "demo"

    with pytest.raises(ValueError, match="outside allowed root"):
        repository_relative_path(tmp_path, root)


def test_repository_relative_path_rejects_non_git_directory(tmp_path: Path) -> None:
    root = tmp_path / "projects"
    directory = root / "plain"
    directory.mkdir(parents=True)

    with pytest.raises(ValueError, match="not a git repository root"):
        repository_relative_path(directory, root)
