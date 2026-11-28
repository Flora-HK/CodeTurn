import subprocess
from pathlib import Path

from repairpilot.evaluation.fixtures import prepare_fixture
from tests.unit.evaluation.test_loader import write_task


def test_fixture_builder_creates_isolated_git_commit(tmp_path: Path) -> None:
    task_dir = write_task(tmp_path / "tasks")
    (task_dir / "repo" / "a.py").write_text("value = 1\n", encoding="utf-8")
    destination = tmp_path / "prepared"
    destination.mkdir()

    fixture = prepare_fixture(task_dir, destination)

    assert fixture.source == destination / "repo"
    assert (
        subprocess.run(
            ("git", "-C", str(fixture.source), "rev-parse", "HEAD"),
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout.strip()
        == fixture.base_commit
    )
    assert (fixture.source / "a.py").read_text(encoding="utf-8") == "value = 1\n"
    assert not (fixture.source / "reference.patch").exists()
