import asyncio
import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from codeturn.application.errors import IdempotencyKeyInvalid
from codeturn.application.execution_projection import (
    ExecutionPlanProjection,
    project_execution_plan,
)
from codeturn.application.session_titles import generate_session_title
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.budgets import TurnBudget
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.enums import (
    ApprovalDecision,
    EventType,
    SessionMode,
    SessionStatus,
    TurnStatus,
    WorkspaceState,
)
from codeturn.domain.errors import SessionNotFound, TurnNotFound, VersionConflict
from codeturn.domain.event import SessionEvent
from codeturn.domain.lease import TurnLease
from codeturn.domain.message import UserMessage
from codeturn.domain.recovery import (
    RecoveryAction,
    RecoveryAssessment,
    RecoveryClassification,
    assess_recovery,
)
from codeturn.domain.session import (
    AgentSession,
    create_chat_session,
    create_project_session,
    create_workspace_session,
    transition_session,
)
from codeturn.domain.turn import AgentTurn, new_turn, transition_turn
from codeturn.domain.workspace import WorkspaceSpec
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.ports.checkpoint_store import CheckpointStore
from codeturn.ports.lease_store import LeaseStore
from codeturn.ports.model_provider import ModelProvider
from codeturn.ports.session_store import SessionRepository
from codeturn.ports.workspace_runtime import WorkspaceRuntime
from codeturn.runtime.event_reader import list_all_events
from codeturn.runtime.session_compactor import SessionContextCompactor
from codeturn.runtime.tools.registry import ToolRuntime
from codeturn.runtime.turn_runner import TurnRunner


class SendMessageResult:
    def __init__(self, *, session: AgentSession, turn: AgentTurn) -> None:
        self.session = session
        self.turn = turn


class StartSessionResult:
    def __init__(self, *, session: AgentSession, turn: AgentTurn) -> None:
        self.session = session
        self.turn = turn


class SessionService:
    def __init__(
        self,
        *,
        repository: SessionRepository,
        provider: ModelProvider,
        title_provider: ModelProvider | None = None,
        generate_titles: bool = False,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID] = uuid4,
        run_scheduled_turns: bool = False,
        workspace_runtime: WorkspaceRuntime | None = None,
        tool_runtime: ToolRuntime | None = None,
        artifact_store: ArtifactStore | None = None,
        checkpoint_store: CheckpointStore | None = None,
        lease_store: LeaseStore | None = None,
        context_compactor: SessionContextCompactor | None = None,
        lease_ttl_seconds: int = 60,
        heartbeat_interval_seconds: float | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._title_provider = title_provider or provider
        self._generate_titles = generate_titles
        self._clock = clock
        self._id_factory = id_factory
        self._run_scheduled_turns = run_scheduled_turns
        self._workspace_runtime = workspace_runtime
        self._tool_runtime = tool_runtime
        self._artifact_store = artifact_store
        self._checkpoint_store = checkpoint_store
        self._lease_store = lease_store
        self._context_compactor = context_compactor
        self._lease_ttl_seconds = lease_ttl_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds
        self._turn_runner = TurnRunner(
            repository=repository,
            provider=provider,
            clock=clock,
            id_factory=id_factory,
            tool_runtime=tool_runtime,
            is_cancelled=self._cancellation_requested,
            wait_for_cancel=self._wait_for_cancel,
            checkpoint_store=checkpoint_store,
            artifact_store=artifact_store,
            context_compactor=context_compactor,
        )
        self._scheduled: dict[UUID, asyncio.Task[None]] = {}
        self._approval_decision_lock = asyncio.Lock()
        self._pending_approval_executions: dict[
            UUID,
            tuple[AgentSession, AgentTurn, ApprovalDecision, str],
        ] = {}
        self._approval_inflight: dict[
            UUID,
            tuple[UUID, UUID, ApprovalDecision],
        ] = {}
        self._idempotent: dict[str, tuple[str, object]] = {}
        self._cancel_requested: set[UUID] = set()
        self._cancel_events: dict[UUID, asyncio.Event] = {}
        self._heartbeats: dict[UUID, asyncio.Task[None]] = {}
        self._title_tasks: set[asyncio.Task[None]] = set()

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

    async def start_session(
        self,
        *,
        title: str,
        repository_ref: str | None,
        test_command: tuple[str, ...],
        initial_message: str,
        allowed_paths: tuple[str, ...] = (),
        provider_profile: str = "default",
        idempotency_key: str,
    ) -> StartSessionResult:
        request_hash = self._request_hash(
            {
                "title": title,
                "repository_ref": repository_ref,
                "test_command": list(test_command),
                "initial_message": initial_message,
                "allowed_paths": list(allowed_paths),
                "provider_profile": provider_profile,
            }
        )
        cached = self._replay("START_SESSION", idempotency_key, request_hash)
        if isinstance(cached, StartSessionResult):
            return cached
        if self._workspace_runtime is None or not test_command:
            raise ValueError("workspace session requires workspace runtime and test command")

        workspace = await self._workspace_runtime.create(
            WorkspaceSpec(
                repository_ref=repository_ref,
                allowed_paths=allowed_paths,
            )
        )
        now = self._clock()
        message_id = self._id_factory()
        initial_session = create_workspace_session(
            session_id=self._id_factory(),
            title=title,
            repository_ref=repository_ref,
            base_commit=workspace.base_commit,
            workspace_ref=workspace,
            test_command=test_command,
            allowed_paths=allowed_paths,
            provider_profile=provider_profile,
            created_at=now,
        )
        turn = new_turn(
            turn_id=self._id_factory(),
            session_id=initial_session.id,
            user_message_id=message_id,
            created_at=now,
            base_commit=workspace.base_commit,
        )
        user_message = UserMessage(
            message_id=message_id,
            session_id=initial_session.id,
            turn_id=turn.id,
            content=initial_message,
            event_sequence=2,
            created_at=now,
        )
        turn = turn.model_copy(update={"last_event_sequence": 3})
        session = initial_session.model_copy(
            update={
                "active_turn_id": turn.id,
                "last_event_sequence": 3,
                "version": 2,
                "updated_at": now,
            }
        )
        events = (
            SessionEvent(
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
            ),
            SessionEvent(
                event_id=self._id_factory(),
                session_id=session.id,
                turn_id=turn.id,
                sequence=2,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=now,
                payload={
                    "message_id": str(message_id),
                    "content": initial_message,
                },
            ),
            SessionEvent(
                event_id=self._id_factory(),
                session_id=session.id,
                turn_id=turn.id,
                sequence=3,
                type=EventType.TURN_QUEUED,
                created_at=now,
                payload={"user_message_id": str(message_id)},
            ),
        )
        try:
            await self._repository.create_started_session(
                session,
                events,
                turn,
                user_message,
            )
        except Exception:
            await self._workspace_runtime.destroy(workspace)
            raise
        result = StartSessionResult(session=session, turn=turn)
        self._remember("START_SESSION", idempotency_key, request_hash, result)
        if self._run_scheduled_turns:
            self._schedule(session.id)
        if self._generate_titles:
            self._schedule_title_generation(session.id, initial_message, session.title)
        return result

    async def rename_session(
        self,
        session_id: UUID,
        *,
        title: str,
        expected_session_version: int,
        idempotency_key: str,
    ) -> AgentSession:
        normalized = " ".join(title.strip().split())
        if not normalized:
            raise ValueError("session title cannot be empty")
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "title": normalized,
                "expected_session_version": expected_session_version,
            }
        )
        cached = self._replay("RENAME_SESSION", idempotency_key, request_hash)
        if isinstance(cached, AgentSession):
            return cached

        current = await self.get_session(session_id)
        if current.version != expected_session_version:
            raise VersionConflict("session version conflict")
        now = self._clock()
        updated = current.model_copy(
            update={
                "title": normalized,
                "updated_at": now,
                "version": current.version + 1,
                "last_event_sequence": current.last_event_sequence + 1,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session_id,
            sequence=updated.last_event_sequence,
            type=EventType.SESSION_TITLE_UPDATED,
            created_at=now,
            payload={
                "old_title": current.title,
                "title": normalized,
                "source": "MANUAL",
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current.last_event_sequence,
            session=updated,
        )
        self._remember("RENAME_SESSION", idempotency_key, request_hash, updated)
        return updated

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
        budget: TurnBudget | None = None,
    ) -> SendMessageResult:
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "content": content,
                "expected_session_version": expected_session_version,
                "budget": budget.model_dump(mode="json") if budget else None,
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
            budget=budget,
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

    async def get_turn(self, turn_id: UUID) -> AgentTurn:
        turn = await self._repository.get_turn(turn_id)
        if turn is None:
            raise TurnNotFound("turn was not found")
        return turn

    async def get_execution_plan(
        self,
        session_id: UUID,
        turn_id: UUID,
    ) -> ExecutionPlanProjection:
        await self.get_session(session_id)
        turn = await self.get_turn(turn_id)
        if turn.session_id != session_id:
            raise TurnNotFound("turn does not belong to session")
        events = await list_all_events(self._repository, session_id)
        return project_execution_plan(
            events,
            turn_id=turn.id,
            turn_status=turn.status,
            last_event_sequence=turn.last_event_sequence,
            no_progress_limit=turn.budget.no_progress_limit,
        )

    async def decide_approval(
        self,
        session_id: UUID,
        turn_id: UUID,
        approval_id: UUID,
        *,
        decision: ApprovalDecision,
        expected_turn_version: int,
        reason: str,
        idempotency_key: str,
    ) -> AgentTurn:
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "turn_id": str(turn_id),
                "approval_id": str(approval_id),
                "decision": decision.value,
                "expected_turn_version": expected_turn_version,
                "reason": reason,
            }
        )
        cached = self._replay("DECIDE_APPROVAL", idempotency_key, request_hash)
        if isinstance(cached, AgentTurn):
            return await self.get_turn(cached.id)
        async with self._approval_decision_lock:
            session = await self.get_session(session_id)
            turn = await self.get_turn(turn_id)
            inflight = self._approval_inflight.get(session_id)
            if inflight is not None:
                inflight_turn_id, inflight_approval_id, inflight_decision = inflight
                if (
                    inflight_turn_id == turn_id
                    and inflight_approval_id == approval_id
                ):
                    if inflight_decision is not decision:
                        raise VersionConflict("approval decision is already in progress")
                    return turn
            if turn.version != expected_turn_version:
                raise VersionConflict("turn version conflict")
            if (
                turn.status is not TurnStatus.WAITING_APPROVAL
                or turn.pending_approval is None
                or turn.pending_approval.approval_id != approval_id
            ):
                raise VersionConflict("approval request is not pending")
            self._remember("DECIDE_APPROVAL", idempotency_key, request_hash, turn)
            self._pending_approval_executions[session_id] = (
                session,
                turn,
                decision,
                reason,
            )
            self._approval_inflight[session_id] = (turn_id, approval_id, decision)
            self._schedule_approval(session_id)
            return turn

    async def cancel_turn(
        self,
        session_id: UUID,
        turn_id: UUID,
        *,
        expected_turn_version: int,
        reason: str,
        idempotency_key: str,
    ) -> AgentTurn:
        request_hash = self._request_hash(
            {
                "session_id": str(session_id),
                "turn_id": str(turn_id),
                "expected_turn_version": expected_turn_version,
                "reason": reason,
            }
        )
        cached = self._replay("CANCEL_TURN", idempotency_key, request_hash)
        if isinstance(cached, AgentTurn):
            return await self.get_turn(cached.id)
        session = await self.get_session(session_id)
        turn = await self.get_turn(turn_id)
        if turn.session_id != session_id:
            raise VersionConflict("turn does not belong to session")
        if turn.version != expected_turn_version:
            raise VersionConflict("turn version conflict")
        if turn.status in {
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
        }:
            return turn
        if turn.status is TurnStatus.RUNNING:
            self._cancel_requested.add(turn.id)
            self._cancel_events.setdefault(turn.id, asyncio.Event()).set()
            self._remember("CANCEL_TURN", idempotency_key, request_hash, turn)
            return turn
        cancelled = transition_turn(
            turn,
            TurnStatus.CANCELLED,
            at=self._clock(),
            expected_version=turn.version,
        )
        for attempt in range(4):
            session = await self.get_session(session_id)
            sequence = session.last_event_sequence + 1
            projected = cancelled.model_copy(update={"last_event_sequence": sequence})
            active_turn_id = None if session.active_turn_id == turn.id else session.active_turn_id
            updated_session = session.model_copy(
                update={
                    "active_turn_id": active_turn_id,
                    "last_event_sequence": sequence,
                    "updated_at": self._clock(),
                }
            )
            event = SessionEvent(
                event_id=self._id_factory(),
                session_id=session_id,
                turn_id=turn.id,
                sequence=sequence,
                type=EventType.TURN_CANCELLED,
                created_at=self._clock(),
                payload={"reason": reason, "cancelled_by": "operator"},
            )
            try:
                await self._repository.apply_event(
                    event,
                    expected_sequence=session.last_event_sequence,
                    session=updated_session,
                    turn=projected,
                )
                cancelled = projected
                break
            except VersionConflict:
                if attempt == 3:
                    raise
        self._remember("CANCEL_TURN", idempotency_key, request_hash, cancelled)
        return cancelled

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
            type=(EventType.SESSION_ARCHIVED if archived else EventType.SESSION_UNARCHIVED),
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

    async def wait_for_title_tasks(self) -> None:
        while self._title_tasks:
            tasks = tuple(self._title_tasks)
            await asyncio.gather(*tasks, return_exceptions=True)
            self._title_tasks.difference_update(tasks)

    async def shutdown(self) -> None:
        for task in tuple(self._heartbeats.values()):
            task.cancel()
        if self._heartbeats:
            await asyncio.gather(
                *tuple(self._heartbeats.values()),
                return_exceptions=True,
            )
        for task in tuple(self._scheduled.values()):
            task.cancel()
        if self._scheduled:
            await asyncio.gather(*tuple(self._scheduled.values()), return_exceptions=True)
        for task in tuple(self._title_tasks):
            task.cancel()
        if self._title_tasks:
            await asyncio.gather(*tuple(self._title_tasks), return_exceptions=True)
        self._title_tasks.clear()

    def _schedule(self, session_id: UUID) -> None:
        if session_id in self._scheduled:
            return
        task = asyncio.create_task(self._drain_session(session_id))
        self._scheduled[session_id] = task

    def _schedule_approval(self, session_id: UUID) -> None:
        if session_id in self._scheduled:
            return
        request = self._pending_approval_executions.pop(session_id, None)
        if request is None:
            return
        session, turn, decision, reason = request
        self._scheduled[session_id] = asyncio.create_task(
            self._execute_approval(
                session,
                turn,
                decision=decision,
                reason=reason,
            )
        )

    def _schedule_title_generation(
        self,
        session_id: UUID,
        prompt: str,
        initial_title: str,
    ) -> None:
        task = asyncio.create_task(
            self._generate_title(session_id, prompt, initial_title)
        )
        self._title_tasks.add(task)
        task.add_done_callback(self._title_tasks.discard)

    async def _generate_title(
        self,
        session_id: UUID,
        prompt: str,
        initial_title: str,
    ) -> None:
        try:
            title = await generate_session_title(self._title_provider, prompt)
            if title is None:
                return
            for _ in range(3):
                current = await self.get_session(session_id)
                if current.title != initial_title:
                    return
                now = self._clock()
                updated = current.model_copy(
                    update={
                        "title": title,
                        "updated_at": now,
                        "version": current.version + 1,
                        "last_event_sequence": current.last_event_sequence + 1,
                    }
                )
                event = SessionEvent(
                    event_id=self._id_factory(),
                    session_id=session_id,
                    sequence=updated.last_event_sequence,
                    type=EventType.SESSION_TITLE_UPDATED,
                    created_at=now,
                    payload={
                        "old_title": current.title,
                        "title": title,
                        "source": "AUTO",
                    },
                )
                try:
                    await self._repository.apply_event(
                        event,
                        expected_sequence=current.last_event_sequence,
                        session=updated,
                    )
                    return
                except VersionConflict:
                    await asyncio.sleep(0)
        except Exception:
            return

    async def _drain_session(self, session_id: UUID) -> None:
        try:
            while True:
                turns = await self._repository.list_turns(session_id)
                if any(
                    turn.status in {TurnStatus.RUNNING, TurnStatus.WAITING_APPROVAL}
                    for turn in turns
                ):
                    return
                queued = next(
                    (turn for turn in turns if turn.status is TurnStatus.QUEUED),
                    None,
                )
                if queued is None:
                    return
                session = await self.get_session(session_id)
                if session.status is SessionStatus.ARCHIVED:
                    return
                lease = await self._acquire_lease(queued.id)
                if self._lease_store is not None and lease is None:
                    return
                heartbeat = self._start_heartbeat(lease, queued.id)
                try:
                    session = await self._attach_project_workspace(session)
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
                    if self._checkpoint_store is not None:
                        checkpoint = TurnCheckpoint(
                            checkpoint_id=self._id_factory(),
                            session_id=session_id,
                            turn_id=running.id,
                            version=running.last_event_sequence,
                            last_event_sequence=running.last_event_sequence,
                            next_step=running.current_step,
                            workspace_ref=session.workspace_ref,
                            created_at=self._clock(),
                        )
                        await self._checkpoint_store.save(checkpoint)
                        current_session = await self.get_session(session_id)
                        checkpoint_sequence = current_session.last_event_sequence + 1
                        running = running.model_copy(
                            update={"last_event_sequence": checkpoint_sequence}
                        )
                        current_session = current_session.model_copy(
                            update={
                                "last_event_sequence": checkpoint_sequence,
                                "updated_at": self._clock(),
                            }
                        )
                        await self._repository.apply_event(
                            SessionEvent(
                                event_id=self._id_factory(),
                                session_id=session_id,
                                turn_id=running.id,
                                sequence=checkpoint_sequence,
                                type=EventType.CHECKPOINT_SAVED,
                                created_at=self._clock(),
                                payload={
                                    "checkpoint_id": str(checkpoint.checkpoint_id),
                                    "last_event_sequence": checkpoint.last_event_sequence,
                                },
                            ),
                            expected_sequence=current_session.last_event_sequence - 1,
                            session=current_session,
                            turn=running,
                        )
                        updated_session = current_session
                    final_turn = await self._turn_runner.run(updated_session, running)
                    if final_turn.status in {
                        TurnStatus.COMPLETED,
                        TurnStatus.FAILED,
                        TurnStatus.CANCELLED,
                    }:
                        await self._finalize_workspace(session_id, final_turn)
                    if final_turn.status not in {
                        TurnStatus.COMPLETED,
                        TurnStatus.FAILED,
                        TurnStatus.CANCELLED,
                    }:
                        return
                except VersionConflict as exc:
                    current = await self._repository.get_turn(queued.id)
                    if current is not None and current.status not in {
                        TurnStatus.COMPLETED,
                        TurnStatus.FAILED,
                        TurnStatus.CANCELLED,
                    }:
                        await self._fail_turn(
                            session_id,
                            current,
                            "WORKSPACE_UNAVAILABLE",
                            str(exc),
                        )
                    return
                finally:
                    self._cancel_events.pop(queued.id, None)
                    await self._release_lease(lease, heartbeat)
        finally:
            self._scheduled.pop(session_id, None)
            self._schedule_approval(session_id)

    async def _execute_approval(
        self,
        session: AgentSession,
        turn: AgentTurn,
        *,
        decision: ApprovalDecision,
        reason: str,
    ) -> None:
        pending = turn.pending_approval
        if pending is None:
            self._approval_inflight.pop(session.id, None)
            return
        current_turn = await self._repository.get_turn(turn.id)
        if (
            current_turn is None
            or current_turn.status is not TurnStatus.WAITING_APPROVAL
            or current_turn.pending_approval is None
            or current_turn.pending_approval.approval_id != pending.approval_id
        ):
            self._approval_inflight.pop(session.id, None)
            self._scheduled.pop(session.id, None)
            return
        lease = await self._acquire_lease(turn.id)
        if self._lease_store is not None and lease is None:
            self._scheduled.pop(session.id, None)
            self._schedule_approval(session.id)
            return
        heartbeat = self._start_heartbeat(lease, turn.id)
        try:
            session = await self.get_session(session.id)
            session = await self._attach_project_workspace(session)
            final_turn = await self._turn_runner.resume_after_approval(
                session,
                turn,
                decision=decision,
                reason=reason,
            )
            if final_turn.status in {
                TurnStatus.COMPLETED,
                TurnStatus.FAILED,
                TurnStatus.CANCELLED,
            }:
                await self._finalize_workspace(session.id, final_turn)
        except Exception:
            current = await self._repository.get_turn(turn.id)
            if current is not None and current.status not in {
                TurnStatus.COMPLETED,
                TurnStatus.FAILED,
                TurnStatus.CANCELLED,
            }:
                await self._fail_turn(
                    session.id,
                    current,
                    "WORKSPACE_UNAVAILABLE",
                    "approval execution could not continue",
                )
        finally:
            self._cancel_events.pop(turn.id, None)
            await self._release_lease(lease, heartbeat)
            inflight = self._approval_inflight.get(session.id)
            if (
                inflight is not None
                and inflight[0] == turn.id
                and inflight[1] == pending.approval_id
            ):
                self._approval_inflight.pop(session.id, None)
            self._scheduled.pop(session.id, None)
            self._schedule_approval(session.id)
            turns = await self._repository.list_turns(session.id)
            if any(turn.status is TurnStatus.QUEUED for turn in turns):
                self._schedule(session.id)

    async def _fail_turn(
        self,
        session_id: UUID,
        turn: AgentTurn,
        failure_code: str,
        summary: str,
    ) -> AgentTurn:
        session = await self.get_session(session_id)
        now = self._clock()
        failed = transition_turn(
            turn,
            TurnStatus.FAILED,
            at=now,
            expected_version=turn.version,
            failure_code=failure_code,
        )
        sequence = session.last_event_sequence + 1
        failed = failed.model_copy(update={"last_event_sequence": sequence})
        updated_session = session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session_id,
            turn_id=turn.id,
            sequence=sequence,
            type=EventType.TURN_FAILED,
            created_at=now,
            payload={"error_code": failure_code, "summary": summary},
        )
        await self._repository.apply_event(
            event,
            expected_sequence=session.last_event_sequence,
            session=updated_session,
            turn=failed,
        )
        return failed

    async def _finalize_workspace(
        self,
        session_id: UUID,
        turn: AgentTurn,
    ) -> None:
        session = await self.get_session(session_id)
        if (
            session.mode is not SessionMode.PROJECT
            or session.workspace_ref is None
            or self._workspace_runtime is None
            or turn.status not in {TurnStatus.COMPLETED, TurnStatus.FAILED, TurnStatus.CANCELLED}
        ):
            return
        result_commit = await self._workspace_runtime.commit(session.workspace_ref)
        workspace_ref = session.workspace_ref.model_copy(
            update={
                "state": WorkspaceState.READY,
                "head_commit": result_commit,
                "generation": (
                    session.workspace_ref.generation
                    + (
                        1
                        if result_commit
                        != session.workspace_ref.current_head_commit
                        else 0
                    )
                ),
            }
        )
        turn = turn.model_copy(
            update={
                "result_commit": result_commit,
                "updated_at": self._clock(),
            }
        )
        sequence = session.last_event_sequence + 1
        turn = turn.model_copy(update={"last_event_sequence": sequence})
        updated_session = session.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": self._clock(),
                "workspace_ref": workspace_ref,
            }
        )
        checkpoint_id: UUID | None = None
        if self._checkpoint_store is not None:
            events = await list_all_events(self._repository, session_id)
            completed_tool_call_ids = tuple(
                {
                    UUID(str(event.payload["tool_call_id"]))
                    for event in events
                    if event.type is EventType.OBSERVATION_RECORDED
                    and event.payload.get("tool_call_id")
                }
            )
            checkpoint = TurnCheckpoint(
                checkpoint_id=self._id_factory(),
                session_id=session_id,
                turn_id=turn.id,
                version=sequence,
                last_event_sequence=session.last_event_sequence,
                next_step=turn.current_step,
                completed_tool_call_ids=completed_tool_call_ids,
                workspace_ref=workspace_ref,
                created_at=self._clock(),
            )
            await self._checkpoint_store.save(checkpoint)
            checkpoint_id = checkpoint.checkpoint_id
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session_id,
            turn_id=turn.id,
            sequence=sequence,
            type=EventType.CHECKPOINT_SAVED,
            created_at=self._clock(),
            payload={
                "turn_id": str(turn.id),
                "result_commit": result_commit,
                "checkpoint_id": (str(checkpoint_id) if checkpoint_id is not None else None),
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=session.last_event_sequence,
            session=updated_session,
            turn=turn,
        )

    def _cancellation_requested(self, turn_id: UUID) -> bool:
        return turn_id in self._cancel_requested

    async def _wait_for_cancel(self, turn_id: UUID) -> None:
        await self._cancel_events.setdefault(turn_id, asyncio.Event()).wait()

    async def recover(self) -> None:
        sessions = await self._repository.list_sessions()
        for session in sessions:
            if session.status is SessionStatus.ARCHIVED:
                continue
            turns = await self._repository.list_turns(session.id)
            active = next(
                (
                    turn
                    for turn in turns
                    if turn.status in {TurnStatus.RUNNING, TurnStatus.WAITING_APPROVAL}
                ),
                None,
            )
            if active is not None and active.status is TurnStatus.RUNNING:
                if session.id not in self._scheduled:
                    self._scheduled[session.id] = asyncio.create_task(
                        self._recover_running_turn(session, active)
                    )
                continue
            if active is None and any(turn.status is TurnStatus.QUEUED for turn in turns):
                self._schedule(session.id)

    async def _recover_running_turn(
        self,
        session: AgentSession,
        turn: AgentTurn,
    ) -> None:
        lease = await self._acquire_lease(turn.id)
        if self._lease_store is not None and lease is None:
            self._scheduled.pop(session.id, None)
            return
        heartbeat = self._start_heartbeat(lease, turn.id)
        try:
            events = await list_all_events(self._repository, session.id)
            try:
                checkpoint = (
                    await self._checkpoint_store.latest(turn.id)
                    if self._checkpoint_store is not None
                    else None
                )
            except Exception:
                checkpoint = None
            workspace_available = not (
                session.mode is SessionMode.PROJECT
                and (
                    session.workspace_ref is None
                    or session.workspace_ref.state.value != "READY"
                    or self._workspace_runtime is None
                )
            )
            if workspace_available and session.mode is SessionMode.PROJECT:
                try:
                    session = await self._attach_project_workspace(session)
                except Exception:
                    workspace_available = False
            assessment = assess_recovery(
                turn,
                events,
                checkpoint,
                workspace_available=workspace_available,
                workspace_id=(
                    session.workspace_ref.workspace_id
                    if session.workspace_ref is not None
                    else None
                ),
                workspace_base_commit=(
                    session.workspace_ref.base_commit
                    if session.workspace_ref is not None
                    else None
                ),
            )
            if assessment.classification in {
                RecoveryClassification.CHECKPOINT_INVALID,
                RecoveryClassification.TOOL_RESULT_UNCERTAIN,
                RecoveryClassification.WORKSPACE_UNAVAILABLE,
            }:
                failed = await self._fail_turn(
                    session.id,
                    turn,
                    assessment.classification.value,
                    assessment.classification.value.lower().replace("_", " "),
                )
                await self._finalize_workspace(session.id, failed)
                return
            if assessment.classification in {
                RecoveryClassification.TERMINAL,
                RecoveryClassification.WAIT_FOR_APPROVAL,
            }:
                return

            resumed = await self._record_turn_resumed(
                session,
                turn,
                assessment,
                resume_kind="PROCESS_RECOVERY",
            )
            if assessment.action is RecoveryAction.RETRY_MODEL:
                if assessment.step_id is None or assessment.step_index is None:
                    failed = await self._fail_turn(
                        session.id,
                        resumed,
                        "CHECKPOINT_INVALID",
                        "active model step is incomplete",
                    )
                    await self._finalize_workspace(session.id, failed)
                    return
                final_turn = await self._turn_runner.run(session, resumed)
            elif assessment.action is RecoveryAction.REPLAY_MODEL_OUTPUT:
                if (
                    assessment.step_id is None
                    or assessment.step_index is None
                    or assessment.model_output_artifact_id is None
                    or assessment.model_output_sha256 is None
                ):
                    failed = await self._fail_turn(
                        session.id,
                        resumed,
                        "CHECKPOINT_INVALID",
                        "persisted model output reference is incomplete",
                    )
                    await self._finalize_workspace(session.id, failed)
                    return
                final_turn = await self._turn_runner.replay_model_output(
                    session,
                    resumed,
                    step_id=assessment.step_id,
                    step_index=assessment.step_index,
                    artifact_id=assessment.model_output_artifact_id,
                    expected_sha256=assessment.model_output_sha256,
                )
            else:
                final_turn = await self._turn_runner.run(session, resumed)
            if final_turn.status in {
                TurnStatus.COMPLETED,
                TurnStatus.FAILED,
                TurnStatus.CANCELLED,
            }:
                await self._finalize_workspace(session.id, final_turn)
            elif final_turn.status is TurnStatus.QUEUED:
                self._schedule(session.id)
        except Exception:
            current = await self._repository.get_turn(turn.id)
            if current is not None and current.status not in {
                TurnStatus.COMPLETED,
                TurnStatus.FAILED,
                TurnStatus.CANCELLED,
            }:
                await self._fail_turn(
                    session.id,
                    current,
                    "INTERNAL_ERROR",
                    "turn recovery failed",
                )
        finally:
            self._cancel_events.pop(turn.id, None)
            await self._release_lease(lease, heartbeat)
            self._scheduled.pop(session.id, None)
            self._schedule_approval(session.id)

    async def _record_turn_resumed(
        self,
        session: AgentSession,
        turn: AgentTurn,
        assessment: RecoveryAssessment,
        *,
        resume_kind: str,
    ) -> AgentTurn:
        current = await self.get_session(session.id)
        sequence = current.last_event_sequence + 1
        resumed = turn.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": self._clock(),
            }
        )
        updated_session = current.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": self._clock(),
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            step_id=assessment.step_id,
            sequence=sequence,
            type=EventType.TURN_RESUMED,
            created_at=self._clock(),
            payload={
                "resume_kind": resume_kind,
                "resume_action": assessment.action.value,
                "classification": assessment.classification.value,
                "checkpoint_id": (
                    str(assessment.checkpoint_id)
                    if assessment.checkpoint_id is not None
                    else None
                ),
                "step_index": assessment.step_index,
                "model_output_artifact_id": (
                    str(assessment.model_output_artifact_id)
                    if assessment.model_output_artifact_id is not None
                    else None
                ),
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current.last_event_sequence,
            session=updated_session,
            turn=resumed,
        )
        return resumed

    async def _attach_project_workspace(
        self,
        session: AgentSession,
    ) -> AgentSession:
        if session.mode is not SessionMode.PROJECT:
            return session
        if session.workspace_ref is None or self._workspace_runtime is None:
            raise VersionConflict("project workspace is unavailable")
        attached = await self._workspace_runtime.attach(session.workspace_ref)
        if attached.state.value != "READY":
            raise VersionConflict("project workspace is unavailable")
        return session.model_copy(update={"workspace_ref": attached})

    async def _acquire_lease(self, turn_id: UUID) -> TurnLease | None:
        if self._lease_store is None:
            return None
        return await self._lease_store.acquire(
            turn_id,
            self._id_factory(),
            now=self._clock(),
            ttl_seconds=self._lease_ttl_seconds,
        )

    def _start_heartbeat(
        self,
        lease: TurnLease | None,
        turn_id: UUID,
    ) -> asyncio.Task[None] | None:
        if lease is None:
            return None
        task = asyncio.create_task(self._renew_lease(lease, turn_id))
        self._heartbeats[turn_id] = task
        return task

    async def _renew_lease(self, lease: TurnLease, turn_id: UUID) -> None:
        if self._lease_store is None:
            return
        interval = self._heartbeat_interval_seconds or max(
            self._lease_ttl_seconds / 3,
            0.1,
        )
        while True:
            await asyncio.sleep(interval)
            if not await self._lease_store.renew(
                lease,
                now=self._clock(),
                ttl_seconds=self._lease_ttl_seconds,
            ):
                self._cancel_requested.add(turn_id)
                return

    async def _release_lease(
        self,
        lease: TurnLease | None,
        heartbeat: asyncio.Task[None] | None,
    ) -> None:
        if heartbeat is not None:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
            self._heartbeats.pop(lease.turn_id if lease is not None else UUID(int=0), None)
        if lease is not None and self._lease_store is not None:
            await self._lease_store.release(lease)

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
