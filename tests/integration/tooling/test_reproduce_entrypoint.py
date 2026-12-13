import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform != "win32",
        reason="Windows local reproduction entrypoint",
    ),
]


def test_reproduce_script_preflight_is_executable() -> None:
    powershell = shutil.which("powershell")
    assert powershell, "Windows PowerShell is required for the local reproduction entrypoint"

    result = subprocess.run(
        (
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "reproduce.ps1"),
            "-Mode",
            "Check",
        ),
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )

    assert result.returncode == 0, result.stderr or result.stdout
    assert "preflight ok" in result.stdout.lower()
