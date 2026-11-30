import asyncio
import sys
from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceUnavailable
from codeturn.adapters.workspace.snapshot import run_git
from codeturn.ports.repository_picker import RepositoryPickerUnavailable


class FolderPickerUnavailable(RepositoryPickerUnavailable):
    pass


class WindowsRepositoryPicker:
    async def pick(self, initial_directory: Path) -> str | None:
        selected = await pick_windows_folder(initial_directory)
        if selected is None:
            return None
        return repository_relative_path(selected, initial_directory)


async def pick_windows_folder(initial_directory: Path) -> Path | None:
    if sys.platform != "win32":
        raise FolderPickerUnavailable("repository picker is only available on Windows")
    escaped = str(initial_directory).replace("'", "''")
    script = f"""
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = "选择 CodeTurn 仓库"
$dialog.SelectedPath = '{escaped}'
$result = $dialog.ShowDialog()
if ($result -eq [System.Windows.Forms.DialogResult]::OK) {{
    [Console]::Out.Write($dialog.SelectedPath)
}}
"""
    try:
        process = await asyncio.create_subprocess_exec(
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-STA",
            "-Command",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise FolderPickerUnavailable("repository picker could not start") from exc
    stdout, _ = await process.communicate()
    if process.returncode != 0:
        raise FolderPickerUnavailable("repository picker failed")
    selected = stdout.decode("utf-8", errors="replace").strip()
    return Path(selected) if selected else None


def repository_relative_path(selected: Path, allowed_root: Path) -> str:
    try:
        root = allowed_root.resolve(strict=True)
        resolved = selected.resolve(strict=True)
    except OSError as exc:
        raise ValueError("selected path is unavailable") from exc
    if not resolved.is_dir() or not resolved.is_relative_to(root):
        raise ValueError("repository path is outside allowed root")
    try:
        top_level = Path(
            run_git("rev-parse", "--show-toplevel", cwd=resolved)
        ).resolve(strict=True)
    except WorkspaceUnavailable as exc:
        raise ValueError("selected path is not a git repository root") from exc
    if top_level != resolved:
        raise ValueError("selected path is not a git repository root")
    return resolved.relative_to(root).as_posix()
