import asyncio
import logging
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.database.tables import agent_artifacts, agent_checkpoints, agent_turns
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import Message
from codeturn.domain.session import AgentSession
from codeturn.domain.turn import AgentTurn

ROOT = Path(__file__).resolve().parents[3]
DATABASE_ENV = "CODETURN_CRASH_DATABASE_URL"
LOGGER = logging.getLogger("codeturn.crash_harness")


@dataclass(frozen=True, slots=True)
class ArtifactState:
    artifact_id: UUID
    turn_id: UUID | None
    kind: str
    sha256: str
    storage_ref: str


@dataclass(frozen=True, slots=True)
class RuntimeState:
    session: AgentSession
    turns: tuple[AgentTurn, ...]
    events: tuple[SessionEvent, ...]
    messages: tuple[Message, ...]
    artifacts: tuple[ArtifactState, ...]
    checkpoints: tuple[TurnCheckpoint, ...]
    lease_owner: UUID | None
    lease_expires_at: datetime | None

    def event_count(self, event_type: str) -> int:
        return sum(event.type.value == event_type for event in self.events)

    def latest_turn(self) -> AgentTurn:
        if not self.turns:
            raise AssertionError("session has no turn")
        return self.turns[-1]


class ChildApp:
    def __init__(
        self,
        *,
        process: subprocess.Popen[bytes],
        command: tuple[str, ...],
        base_url: str,
        log_path: Path,
        log_stream: Any,
    ) -> None:
        self.process = process
        self.command = command
        self.base_url = base_url
        self.log_path = log_path
        self._log_stream = log_stream

    @classmethod
    def start(
        cls,
        *,
        scenario: str,
        role: str,
        root: Path,
        barrier_dir: Path,
        database_url: str,
    ) -> ChildApp:
        (root / "sources").mkdir(parents=True, exist_ok=True)
        port = _free_port()
        log_path = root / "logs" / f"{scenario}-{role}-{time.time_ns()}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_stream = log_path.open("wb")
        command = (
            sys.executable,
            "-m",
            "tests.integration.support.crash_worker",
            "--scenario",
            scenario,
            "--role",
            role,
            "--root",
            str(root),
            "--barrier-dir",
            str(barrier_dir),
            "--port",
            str(port),
        )
        environment = os.environ.copy()
        environment[DATABASE_ENV] = database_url
        environment["PYTHONUNBUFFERED"] = "1"
        no_proxy = environment.get("NO_PROXY", "")
        environment["NO_PROXY"] = ",".join(
            value
            for value in (no_proxy, "127.0.0.1,localhost,::1")
            if value
        )
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log_stream,
            stderr=subprocess.STDOUT,
        )
        child = cls(
            process=process,
            command=command,
            base_url=f"http://127.0.0.1:{port}",
            log_path=log_path,
            log_stream=log_stream,
        )
        try:
            child.wait_until_ready()
        except Exception:
            child.close()
            raise
        return child

    def client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=10,
            trust_env=False,
        )

    def wait_until_ready(self, timeout: float = 30) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise AssertionError(
                    f"child app exited before readiness: {self.command}\n{self.log_tail()}"
                )
            try:
                with self.client() as client:
                    response = client.get("/api/v1/health/ready")
                if response.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise AssertionError(
            f"child app did not become ready: {self.command}\n{self.log_tail()}"
        )

    def kill(self) -> int:
        pid = self.process.pid
        if self.process.poll() is None:
            self.process.kill()
        exit_code = self.process.wait(timeout=10)
        LOGGER.info(
            "OS_KILL command=%r pid=%s exit_code=%s",
            self.command,
            pid,
            exit_code,
        )
        return exit_code

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)

    def close(self) -> None:
        self.stop()
        self._log_stream.close()

    def log_tail(self, max_chars: int = 4000) -> str:
        self._log_stream.flush()
        try:
            value = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "<log unavailable>"
        return value[-max_chars:]

    def __enter__(self) -> ChildApp:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def create_repository(root: Path) -> Path:
    sources = root / "sources"
    sources.mkdir(parents=True)
    repository = sources / "demo"
    repository.mkdir()
    _git(repository, "init", "-b", "main")
    _git(repository, "config", "user.name", "CodeTurn Test")
    _git(repository, "config", "user.email", "codeturn@example.invalid")
    (repository / "value.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repository / "test_value.py").write_text(
        "from value import VALUE\n\ndef test_value() -> None:\n    assert VALUE == 2\n",
        encoding="utf-8",
    )
    _git(repository, "add", "value.py", "test_value.py")
    _git(repository, "commit", "-m", "initial")
    return repository


def workspace_file(root: Path, session: AgentSession, relative_path: str) -> Path:
    if session.workspace_ref is None:
        raise AssertionError("session has no workspace")
    return (
        root
        / "workspaces"
        / str(session.workspace_ref.workspace_id)
        / "repo"
        / relative_path
    )


def artifact_file(root: Path, session_id: UUID, artifact: ArtifactState) -> Path:
    return root / "artifacts" / str(session_id) / artifact.storage_ref


def side_effect_count(barrier_dir: Path) -> int:
    path = barrier_dir / "side-effects.log"
    if not path.exists():
        return 0
    return len(path.read_text(encoding="utf-8").splitlines())


def wait_for_barrier(barrier_dir: Path, name: str, child: ChildApp, timeout: float = 30) -> None:
    path = barrier_dir / f"{name}.ready"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        if child.process.poll() is not None:
            raise AssertionError(
                f"child exited before barrier {name}: {child.command}\n{child.log_tail()}"
            )
        time.sleep(0.02)
    raise AssertionError(f"barrier {name} was not reached\n{child.log_tail()}")


def wait_for_state(
    database_url: str,
    session_id: UUID,
    predicate: Callable[[RuntimeState], bool],
    *,
    description: str,
    child: ChildApp | None = None,
    timeout: float = 30,
) -> RuntimeState:
    deadline = time.monotonic() + timeout
    latest: RuntimeState | None = None
    while time.monotonic() < deadline:
        latest = asyncio.run(load_runtime_state(database_url, session_id))
        if predicate(latest):
            return latest
        if child is not None and child.process.poll() is not None:
            raise AssertionError(
                f"child exited while waiting for {description}: {child.command}\n"
                f"{child.log_tail()}"
            )
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {description}: {latest}")


async def load_runtime_state(database_url: str, session_id: UUID) -> RuntimeState:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        factory = _session_factory(engine)
        repository = PostgresSessionRepository(factory)
        session = await repository.get_session(session_id)
        if session is None:
            raise AssertionError("session was not found")
        turns = await repository.list_turns(session_id)
        messages = await repository.list_messages(session_id)

        events: list[SessionEvent] = []
        after_sequence = 0
        while True:
            batch = await repository.list_events(
                session_id,
                after_sequence=after_sequence,
                limit=500,
            )
            if not batch:
                break
            events.extend(batch)
            after_sequence = batch[-1].sequence

        async with factory() as db:
            artifact_rows = (
                (
                    await db.execute(
                        select(agent_artifacts)
                        .where(agent_artifacts.c.session_id == session_id)
                        .order_by(agent_artifacts.c.created_at, agent_artifacts.c.artifact_id)
                    )
                )
                .mappings()
                .all()
            )
            checkpoint_rows = (
                (
                    await db.execute(
                        select(agent_checkpoints)
                        .where(agent_checkpoints.c.session_id == session_id)
                        .order_by(agent_checkpoints.c.version)
                    )
                )
                .mappings()
                .all()
            )
            latest_turn_id = turns[-1].id if turns else None
            lease_row = None
            if latest_turn_id is not None:
                lease_row = (
                    (
                        await db.execute(
                            select(
                                agent_turns.c.lease_owner,
                                agent_turns.c.lease_expires_at,
                            ).where(agent_turns.c.id == latest_turn_id)
                        )
                    )
                    .mappings()
                    .one_or_none()
                )

        artifacts = tuple(
            ArtifactState(
                artifact_id=row["artifact_id"],
                turn_id=row["turn_id"],
                kind=row["kind"],
                sha256=row["sha256"],
                storage_ref=row["storage_ref"],
            )
            for row in artifact_rows
        )
        checkpoints = tuple(
            TurnCheckpoint(
                checkpoint_id=row["checkpoint_id"],
                session_id=row["session_id"],
                turn_id=row["turn_id"],
                version=row["version"],
                last_event_sequence=row["last_event_sequence"],
                next_step=row["next_step"],
                completed_tool_call_ids=tuple(
                    UUID(value) for value in row["completed_tool_call_ids"]
                ),
                context_summary_artifact_id=row["context_summary_artifact_id"],
                created_at=row["created_at"],
            )
            for row in checkpoint_rows
        )
        return RuntimeState(
            session=session,
            turns=turns,
            events=tuple(events),
            messages=messages,
            artifacts=artifacts,
            checkpoints=checkpoints,
            lease_owner=(lease_row["lease_owner"] if lease_row is not None else None),
            lease_expires_at=(
                lease_row["lease_expires_at"] if lease_row is not None else None
            ),
        )
    finally:
        await engine.dispose()


async def expire_latest_turn_lease(database_url: str, turn_id: UUID) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        factory = _session_factory(engine)
        async with factory() as db, db.begin():
            await db.execute(
                update(agent_turns)
                .where(agent_turns.c.id == turn_id)
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
    finally:
        await engine.dispose()


def _session_factory(engine: Any):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _git(repository: Path, *args: str) -> None:
    subprocess.run(
        ("git", "-C", str(repository), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
