import asyncio
import subprocess
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from codeturn.api.app import create_app
from codeturn.config.settings import Settings


class FakePicker:
    def __init__(self, callback) -> None:
        self._callback = callback

    async def pick(self, initial_directory: Path):
        return await self._callback(initial_directory)


def make_repo(root: Path, name: str = "demo") -> Path:
    repo = root / name
    repo.mkdir(parents=True)
    subprocess.run(
        ("git", "init", "-b", "main"),
        cwd=repo,
        check=True,
        capture_output=True,
    )
    return repo


def test_repository_picker_returns_relative_git_root(tmp_path: Path) -> None:
    allowed_root = tmp_path / "projects"
    repo = make_repo(allowed_root)

    async def picker(initial_directory: Path) -> str:
        assert initial_directory == allowed_root
        return repo.relative_to(allowed_root).as_posix()

    app = create_app(
        Settings(
            _env_file=None,
            allowed_workspace_root=allowed_root,
        ),
        repository_picker=FakePicker(picker),
    )
    with TestClient(app) as client:
        response = client.post("/api/v1/workspaces/pick-repository")

    assert response.status_code == 200
    assert response.json() == {
        "repository_path": "demo",
        "cancelled": False,
    }


def test_repository_picker_cancel_and_invalid_selection(tmp_path: Path) -> None:
    allowed_root = tmp_path / "projects"
    allowed_root.mkdir()

    async def cancelled(_: Path) -> None:
        return None

    app = create_app(
        Settings(
            _env_file=None,
            allowed_workspace_root=allowed_root,
        ),
        repository_picker=FakePicker(cancelled),
    )
    with TestClient(app) as client:
        response = client.post("/api/v1/workspaces/pick-repository")
    assert response.status_code == 200
    assert response.json() == {
        "repository_path": None,
        "cancelled": True,
    }

    async def invalid(_: Path) -> str:
        raise ValueError("selected path is not a git repository root")

    app = create_app(
        Settings(
            _env_file=None,
            allowed_workspace_root=allowed_root,
        ),
        repository_picker=FakePicker(invalid),
    )
    with TestClient(app) as client:
        response = client.post("/api/v1/workspaces/pick-repository")
    assert response.status_code == 400
    assert response.json()["error"]["message"] == (
        "selected path is not a git repository root"
    )


def test_repository_picker_rejects_concurrent_requests(tmp_path: Path) -> None:
    allowed_root = tmp_path / "projects"
    repo = make_repo(allowed_root)
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_picker(_: Path) -> str:
        started.set()
        await release.wait()
        return repo.relative_to(allowed_root).as_posix()

    async def scenario() -> None:
        app = create_app(
            Settings(
                _env_file=None,
                allowed_workspace_root=allowed_root,
            ),
            repository_picker=FakePicker(slow_picker),
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            first = asyncio.create_task(
                client.post("/api/v1/workspaces/pick-repository")
            )
            await started.wait()
            second = await client.post("/api/v1/workspaces/pick-repository")
            release.set()
            first_response = await first

        assert first_response.status_code == 200
        assert second.status_code == 409

    asyncio.run(scenario())


def test_repository_picker_is_rejected_for_non_loopback_application(
    tmp_path: Path,
) -> None:
    async def picker(_: Path) -> None:
        return None

    app = create_app(
        Settings(
            _env_file=None,
            host="0.0.0.0",
            api_token="test-token",
            allowed_workspace_root=tmp_path,
        ),
        repository_picker=FakePicker(picker),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/workspaces/pick-repository",
            headers={"Authorization": "Bearer test-token"},
        )

    assert response.status_code == 403
