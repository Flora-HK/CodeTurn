import asyncio
import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from codeturn.application.errors import IdempotencyKeyInvalid
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import EventType, SessionMode, SessionStatus, TurnStatus
from codeturn.domain.errors import SessionNotFound, VersionConflict
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import UserMessage
from codeturn.domain.session import (
    AgentSession,
    create_chat_session,
    create_project_session,
    transition_session,
)
from codeturn.domain.turn import AgentTurn, new_turn, transition_turn
from codeturn.domain.workspace import WorkspaceSpec
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.ports.model_provider import ModelProvider
from codeturn.ports.session_store import SessionRepository
from codeturn.ports.workspace_runtime import WorkspaceRuntime
from codeturn.runtime.tools.registry import ToolRuntime
from codeturn.runtime.turn_runner import TurnRunner


class SendMessageResult:
    def __init__(self, *, session: AgentSession, turn: AgentTurn) -> None:
        self.session = session
        self.turn = turn


class SessionService:
    def __init__(
        self,
        *,
        repository: SessionRepository,
        provider: ModelProvider,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID] = uuid4,
        run_scheduled_turns: bool = False,
        workspace_runtime: WorkspaceRuntime | None = None,
        tool_runtime: ToolRuntime | None = None,
        artifact_store: ArtifactStore | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._run_scheduled_turns = run_scheduled_turns
        self._workspace_runtime = workspace_runtime
        self._tool_runtime = tool_runtime
        self._artifact_store = artifact_store
        self._turn_runner = TurnRunner(
            repository=repository,
            provider=provider,
            clock=clock,
            id_factory=id_factory,
            tool_runtime=tool_runtime,
        )
        self._scheduled: dict[UUID, asyncio.Task[None]] = {}
        self._idempotent: dict[str, tuple[str, object]] = {}

    async def create_session(
        self,
        *,
        mode: str,
        title: str,
        repository_ref: str | None = None,
        base_commit: str | None = None,
        test_command: tuple[str, ...] = (),
        allowed_paths: tuple[str, ...] = (),
        provider_profile: str = "default",
        idempotency_key: str,
    ) -> AgentSession:
        request_hash = self._request_hash(
            {
                "mode": mode,
                "title": title,
                "repository_ref": repository_ref,
                "base_commit": base_commit,
                "test_command": list(test_command),
                "allowed_paths": list(allowed_paths),
                "provider_profile": provider_profile,
            }
        )
        cached = self._replay("CREATE_SESSION", idempotency_key, request_hash)
        if isinstance(cached, AgentSession):
            return cached

        selected_mode = SessionMode(mode)
        now = self._clock()
        session_id = self._id_factory()
        if selected_mode is SessionMode.CHAT:
            session = create_chat_session(session_id=session_id, title=title, created_at=now)
        else:
            if repository_ref is None or self._workspace_runtime is None or not test_command:
                raise ValueError("project session requires repository and workspace runtime")
            workspace = await self._workspace_runtime.create(
                WorkspaceSpec(
                    repository_ref=repository_ref,
                    base_commit=base_commit,
                    allowed_paths=allowed_paths,
                )
            )
            try:
                session = create_project_session(
                    session_id=session_id,
                    title=title,
                    repository_ref=repository_ref,
                    base_commit=workspace.base_commit,
                    workspace_ref=workspace,
                    test_command=test_command,
                    allowed_paths=allowed_paths,
                    provider_profile=provider_profile,
                    created_at=now,
                )
            except Exception:
                await self._workspace_runtime.destroy(workspace)
                raise
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            sequence=1,
            type=EventType.SESSION_CREATED,
            created_at=now,
            payload={
                "mode": session.mode.value,
                "title": session.title,
                "repository_ref": session.repository_ref,
            },
        )
        stored = session.model_copy(update={"last_event_sequence": 1})
        try:
            await self._repository.create_session(stored, event)
        except Exception:
            if stored.workspace_ref is not None and self._workspace_runtime is not None:
                await self._workspace_runtime.destroy(stored.workspace_ref)
            raise
        self._remember("CREATE_SESSION", idempotency_key, request_hash, stored)
        return stored

    async def get_session(self, session_id: UUID) -> AgentSession:
        session = await self._repository.get_session(session_id)
        if session is None:
            raise SessionNotFound("session was not found")
        return session

    async def list_sessions(self) -> tuple[AgentSession, ...]:
        return await self._repository.list_sessions()

    async def send_message(
        self,
        session_id: UUID,
        *,
        content: str,
        expected_session_version: int,
        idempotency_key: str,
    ) -> SendMessageResult:
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "content": content,
                "expected_session_version": expected_session_version,
            }
        )
        cached = self._replay("SEND_MESSAGE", idempotency_key, request_hash)
        if isinstance(cached, SendMessageResult):
            return cached

        session = await self.get_session(session_id)
        if session.status is SessionStatus.ARCHIVED:
            raise VersionConflict("session is archived")
        if session.version != expected_session_version:
            raise VersionConflict("session version conflict")

        now = self._clock()
        message_id = self._id_factory()
        turn = new_turn(
            turn_id=self._id_factory(),
            session_id=session.id,
            user_message_id=message_id,
            created_at=now,
            base_commit=session.base_commit,
        )
        user_message = UserMessage(
            message_id=message_id,
            session_id=session.id,
            turn_id=turn.id,
            content=content,
            event_sequence=session.last_event_sequence + 1,
            created_at=now,
        )
        queued_sequence = session.last_event_sequence + 2
        turn = turn.model_copy(update={"last_event_sequence": queued_sequence})
        active_turn_id = session.active_turn_id or turn.id
        updated_session = session.model_copy(
            update={
                "active_turn_id": active_turn_id,
                "last_event_sequence": queued_sequence,
                "updated_at": now,
                "version": session.version + 1,
            }
        )
        events = (
            SessionEvent(
                event_id=self._id_factory(),
                session_id=session.id,
                turn_id=turn.id,
                sequence=user_message.event_sequence,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=now,
                payload={"message_id": str(message_id), "content": content},
            ),
            SessionEvent(
                event_id=self._id_factory(),
                session_id=session.id,
                turn_id=turn.id,
                sequence=queued_sequence,
                type=EventType.TURN_QUEUED,
                created_at=now,
                payload={"user_message_id": str(message_id)},
            ),
        )
        await self._repository.enqueue_turn(
            updated_session,
            turn,
            user_message,
            events,
            expected_version=session.version,
        )
        result = SendMessageResult(session=updated_session, turn=turn)
        self._remember("SEND_MESSAGE", idempotency_key, request_hash, result)
        if self._run_scheduled_turns:
            self._schedule(session.id)
        return result

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]:
        await self.get_session(session_id)
        return await self._repository.list_events(
            session_id,
            after_sequence=after_sequence,
            limit=limit,
        )

    async def list_messages(self, session_id: UUID):
        await self.get_session(session_id)
        return await self._repository.list_messages(session_id)

    async def list_turns(self, session_id: UUID):
        await self.get_session(session_id)
        return await self._repository.list_turns(session_id)

    async def list_artifacts(self, session_id: UUID) -> tuple[ArtifactRef, ...]:
        await self.get_session(session_id)
        if self._artifact_store is None:
            return ()
        return await self._artifact_store.list(session_id)

    async def read_artifact(
        self,
        session_id: UUID,
        artifact_id: UUID,
    ) -> tuple[ArtifactRef, bytes]:
        await self.get_session(session_id)
        if self._artifact_store is None:
            raise SessionNotFound("artifact was not found")
        artifact = next(
            (
                item
                for item in await self._artifact_store.list(session_id)
                if item.artifact_id == artifact_id
            ),
            None,
        )
        if artifact is None:
            raise SessionNotFound("artifact was not found")
        return artifact, await self._artifact_store.get(artifact)

    async def set_archived(
        self,
        session_id: UUID,
        *,
        archived: bool,
        expected_session_version: int,
        idempotency_key: str,
    ) -> AgentSession:
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "archived": archived,
                "expected_session_version": expected_session_version,
            }
        )
        scope = "ARCHIVE_SESSION" if archived else "UNARCHIVE_SESSION"
        cached = self._replay(scope, idempotency_key, request_hash)
        if isinstance(cached, AgentSession):
            return cached

        current = await self.get_session(session_id)
        if current.version != expected_session_version:
            raise VersionConflict("session version conflict")
        now = self._clock()
        target = SessionStatus.ARCHIVED if archived else SessionStatus.ACTIVE
        transitioned = transition_session(
            current,
            target,
            at=now,
            expected_version=current.version,
        )
        sequence = current.last_event_sequence + 1
        transitioned = transitioned.model_copy(update={"last_event_sequence": sequence})
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session_id,
            sequence=sequence,
            type=(
                EventType.SESSION_ARCHIVED
                if archived
                else EventType.SESSION_UNARCHIVED
            ),
            created_at=now,
            payload={"status": target.value},
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current.last_event_sequence,
            session=transitioned,
        )
        self._remember(scope, idempotency_key, request_hash, transitioned)
        return transitioned

    async def wait_for_idle(self) -> None:
        while self._scheduled:
            await asyncio.gather(*tuple(self._scheduled.values()), return_exceptions=True)

    async def shutdown(self) -> None:
        for task in tuple(self._scheduled.values()):
            task.cancel()
        if self._scheduled:
            await asyncio.gather(*tuple(self._scheduled.values()), return_exceptions=True)

    def _schedule(self, session_id: UUID) -> None:
        if session_id in self._scheduled:
            return
        task = asyncio.create_task(self._drain_session(session_id))
        self._scheduled[session_id] = task

    async def _drain_session(self, session_id: UUID) -> None:
        try:
            while True:
                turns = await self._repository.list_turns(session_id)
                queued = next(
                    (turn for turn in turns if turn.status is TurnStatus.QUEUED),
                    None,
                )
                if queued is None:
                    return
                session = await self.get_session(session_id)
                if session.status is SessionStatus.ARCHIVED:
                    return
                if session.mode is SessionMode.PROJECT:
                    if session.workspace_ref is None or self._workspace_runtime is None:
                        raise RuntimeError("project session workspace is unavailable")
                    attached = await self._workspace_runtime.attach(session.workspace_ref)
                    if attached.state.value != "READY":
                        raise RuntimeError("project session workspace is unavailable")
                    if attached != session.workspace_ref:
                        session = session.model_copy(update={"workspace_ref": attached})
                now = self._clock()
                running = transition_turn(
                    queued,
                    TurnStatus.RUNNING,
                    at=now,
                    expected_version=queued.version,
                )
                sequence = session.last_event_sequence + 1
                running = running.model_copy(update={"last_event_sequence": sequence})
                updated_session = session.model_copy(
                    update={
                        "active_turn_id": running.id,
                        "last_event_sequence": sequence,
                        "updated_at": now,
                    }
                )
                event = SessionEvent(
                    event_id=self._id_factory(),
                    session_id=session_id,
                    turn_id=running.id,
                    sequence=sequence,
                    type=EventType.TURN_STARTED,
                    created_at=now,
                )
                await self._repository.apply_event(
                    event,
                    expected_sequence=session.last_event_sequence,
                    session=updated_session,
                    turn=running,
                )
                final_turn = await self._turn_runner.run(updated_session, running)
                if final_turn.status not in {
                    TurnStatus.COMPLETED,
                    TurnStatus.FAILED,
                    TurnStatus.CANCELLED,
                }:
                    return
        finally:
            self._scheduled.pop(session_id, None)

    def _request_hash(self, payload: dict[str, object]) -> str:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _replay(self, scope: str, key: str, request_hash: str) -> object | None:
        if not 16 <= len(key) <= 128:
            raise IdempotencyKeyInvalid("idempotency key length is invalid")
        existing = self._idempotent.get(f"{scope}:{key}")
        if existing is None:
            return None
        if existing[0] != request_hash:
            raise VersionConflict("idempotency key conflicts with an earlier request")
        return existing[1]

    def _remember(
        self,
        scope: str,
        key: str,
        request_hash: str,
        result: object,
    ) -> None:
        if not 16 <= len(key) <= 128:
            raise IdempotencyKeyInvalid("idempotency key length is invalid")
        self._idempotent[f"{scope}:{key}"] = (request_hash, result)
