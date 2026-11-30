import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.destroyed = False
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=70_100),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def create(self, spec):
        assert spec.repository_ref is None
        return self.ref

    async def destroy(self, workspace):
        assert workspace == self.ref
        self.destroyed = True


class FailingRepository(InMemorySessionRepository):
    async def create_started_session(self, session, events, turn, user_message):
        _ = session, events, turn, user_message
        raise RuntimeError("database write failed")


def test_start_session_persists_session_message_turn_and_events_atomically() -> None:
    async def scenario() -> None:
        repository = InMemorySessionRepository()
        service = SessionService(
            repository=repository,
            provider=ScriptedModelProvider(()),
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=FakeWorkspaceRuntime(),
            run_scheduled_turns=False,
        )

        result = await service.start_session(
            title="检查默认工作区",
            repository_ref=None,
            test_command=("python", "-m", "pytest", "-q"),
            initial_message="请列出当前目录",
            idempotency_key="start-session-0001",
        )

        session = await repository.get_session(result.session.id)
        messages = await repository.list_messages(result.session.id)
        turns = await repository.list_turns(result.session.id)
        events = await repository.list_events(result.session.id)

        assert session is not None
        assert session.version == 2
        assert session.repository_ref is None
        assert session.active_turn_id == result.turn.id
        assert [message.content for message in messages] == ["请列出当前目录"]
        assert [turn.id for turn in turns] == [result.turn.id]
        assert [event.type.value for event in events] == [
            "SESSION_CREATED",
            "USER_MESSAGE_RECORDED",
            "TURN_QUEUED",
        ]

    asyncio.run(scenario())


def test_start_session_rolls_back_workspace_when_persistence_fails() -> None:
    async def scenario() -> None:
        workspace_runtime = FakeWorkspaceRuntime()
        service = SessionService(
            repository=FailingRepository(),
            provider=ScriptedModelProvider(()),
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            run_scheduled_turns=False,
        )

        with pytest.raises(RuntimeError, match="database write failed"):
            await service.start_session(
                title="检查默认工作区",
                repository_ref=None,
                test_command=("python", "-m", "pytest", "-q"),
                initial_message="请列出当前目录",
                idempotency_key="start-session-rollback",
            )

        assert workspace_runtime.destroyed is True

    asyncio.run(scenario())
