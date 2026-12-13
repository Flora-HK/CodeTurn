import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
POWERSHELL = shutil.which("powershell")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform != "win32",
        reason="Windows local development entrypoint",
    ),
]


def run_dev(
    *arguments: str,
    state_directory: Path,
    env: dict[str, str] | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess[str]:
    assert POWERSHELL, "Windows PowerShell is required for the local dev entrypoint"
    return subprocess.run(
        (
            POWERSHELL,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "dev.ps1"),
            *arguments,
            "-StateDirectory",
            str(state_directory),
        ),
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        env=env,
    )


def test_dev_status_reports_components_without_starting_them(tmp_path: Path) -> None:
    result = run_dev("Status", state_directory=tmp_path / "run")

    assert result.returncode == 0, result.stderr or result.stdout
    assert "codeturn dev status" in result.stdout.lower()
    assert "backend: stopped" in result.stdout.lower()
    assert "web: stopped" in result.stdout.lower()


def test_start_cmd_forwards_status_action(tmp_path: Path) -> None:
    start_cmd = ROOT / "start.cmd"
    assert start_cmd.is_file()

    result = subprocess.run(
        f'call "{start_cmd}" status',
        shell=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "codeturn dev status" in result.stdout.lower()


def test_dev_stop_without_managed_processes_is_safe(tmp_path: Path) -> None:
    result = run_dev("Stop", state_directory=tmp_path / "run")

    assert result.returncode == 0, result.stderr or result.stdout
    assert "no managed processes" in result.stdout.lower()


def test_dev_status_tolerates_incomplete_state_file(tmp_path: Path) -> None:
    state_directory = tmp_path / "run"
    state_directory.mkdir()
    (state_directory / "dev-state.json").write_text("{}", encoding="utf-8")

    result = run_dev("Status", state_directory=state_directory)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "backend: stopped" in result.stdout.lower()
    assert "web: stopped" in result.stdout.lower()


def test_dev_rejects_unknown_action(tmp_path: Path) -> None:
    result = run_dev("Launch", state_directory=tmp_path / "run")

    assert result.returncode != 0
    assert (
        "cannot validate argument on parameter 'action'" in (result.stderr + result.stdout).lower()
    )


def test_dev_start_fails_fast_and_rolls_back_when_vite_exits(
    tmp_path: Path,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "pnpm.cmd").write_text(
        "@echo off\r\necho Port 5173 is in use, trying another one...\r\nexit /b 1\r\n",
        encoding="utf-8",
    )
    with socket.socket() as api_probe:
        api_probe.bind(("127.0.0.1", 0))
        api_port = api_probe.getsockname()[1]
    with socket.socket() as web_probe:
        web_probe.bind(("127.0.0.1", 0))
        web_port = web_probe.getsockname()[1]
    env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
    }

    result = run_dev(
        "Start",
        "-Mock",
        "-NoBrowser",
        "-ApiPort",
        str(api_port),
        "-WebPort",
        str(web_port),
        state_directory=tmp_path / "run",
        env=env,
        timeout=25,
    )

    assert result.returncode != 0
    assert "web process exited before readiness" in (result.stderr + result.stdout).lower()
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", api_port))
    assert not (tmp_path / "run" / "dev-state.json").exists()
