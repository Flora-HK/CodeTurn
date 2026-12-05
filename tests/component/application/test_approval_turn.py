import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.base import DomainModel
from codeturn.domain.enums import ApprovalDecision, TurnStatus, WorkspaceState
from codeturn.domain.model import ModelResponse
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceRef
from codeturn.runtime.tools.registry import ToolRuntime
from codeturn.runtime.tools.schemas import ApplyPatchResult, RunTestsResult

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 500

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=700),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )
        self.commits = 0

    async def create(self, spec):
        _ = spec
        return self.ref

    async def attach(self, workspace):
        return workspace

    async def destroy(self, workspace):
        _ = workspace

    async def commit(self, workspace):
        self.commits += 1
        return "b" * 40


def model_response(**payload: object) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {"schema_version": "codeturn-v1", **payload},
            ensure_ascii=False,
        ),
        input_tokens=2,
        output_tokens=2,
    )


def call_tool(name: str, arguments: dict) -> ModelResponse:
    return model_response(
        type="CALL_TOOL",
        tool_name=name,
        arguments=arguments,
        reason=f"Use {name}",
    )


def respond(content: str) -> ModelResponse:
    return model_response(type="RESPOND", content=content)


async def wait_for_status(
    service: SessionService,
    turn_id: UUID,
    status: TurnStatus,
):
    for _ in range(200):
        await service.wait_for_idle()
        turn = await service.get_turn(turn_id)
        if turn.status is status:
            return turn
        await asyncio.sleep(0.005)
    raise AssertionError(f"turn did not reach {status}")


def test_patch_and_test_tools_pause_for_approval_and_execute_once() -> None:
    async def scenario() -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        async def patch_handler(arguments: DomainModel, scope: ToolExecutionScope):
            _ = scope
            calls.append(("apply_patch", arguments.model_dump(mode="json")))
            return ApplyPatchResult(
                summary="patch applied",
                changed_paths=("value.py",),
                patch_sha256="c" * 64,
                bytes_applied=80,
                made_progress=True,
            )

        async def test_handler(arguments: DomainModel, scope: ToolExecutionScope):
            _ = scope
            calls.append(("run_tests", arguments.model_dump(mode="json")))
            return RunTestsResult(
                summary="1 passed",
                command=("python", "-m", "pytest", "-q"),
                exit_code=0,
                timed_out=False,
                tests_passed=1,
                tests_failed=0,
                made_progress=True,
            )

        patch = (
            "diff --git a/value.py b/value.py\n"
            "--- a/value.py\n"
            "+++ b/value.py\n"
            "@@ -1 +1 @@\n"
            "-VALUE = 1\n"
            "+VALUE = 2\n"
        )
        provider = ScriptedModelProvider(
            (
                call_tool("apply_patch", {"unified_diff": patch}),
                call_tool("run_tests", {}),
                respond("Patch applied and tests passed."),
            )
        )
        workspace = FakeWorkspaceRuntime()
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=workspace,
            tool_runtime=ToolRuntime(
                handlers={
                    "apply_patch": patch_handler,
                    "run_tests": test_handler,
                }
            ),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Approval flow",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-approval-session-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Fix the value",
            expected_session_version=session.version,
            idempotency_key="send-approval-message-0001",
        )
        waiting = await wait_for_status(service, sent.turn.id, TurnStatus.WAITING_APPROVAL)
        assert calls == []
        assert waiting.pending_approval is not None

        await service.decide_approval(
            session.id,
            waiting.id,
            waiting.pending_approval.approval_id,
            decision=ApprovalDecision.APPROVE,
            expected_turn_version=waiting.version,
            reason="approve patch",
            idempotency_key="approve-patch-tool-0001",
        )
        second_waiting = await wait_for_status(
            service,
            sent.turn.id,
            TurnStatus.WAITING_APPROVAL,
        )
        assert calls == [("apply_patch", {"unified_diff": patch})]
        assert second_waiting.pending_approval is not None
        assert second_waiting.pending_approval.tool_name == "run_tests"

        await service.decide_approval(
            session.id,
            second_waiting.id,
            second_waiting.pending_approval.approval_id,
            decision=ApprovalDecision.APPROVE,
            expected_turn_version=second_waiting.version,
            reason="approve tests",
            idempotency_key="approve-tests-tool-0001",
        )
        completed = await wait_for_status(
            service,
            sent.turn.id,
            TurnStatus.COMPLETED,
        )

        assert [name for name, _ in calls] == ["apply_patch", "run_tests"]
        assert completed.result_commit == "b" * 40
        events = await service.list_events(session.id)
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 2
        tool_call_ids = {
            event.payload["tool_call_id"]
            for event in events
            if event.type.value == "TOOL_STARTED"
        }
        for tool_call_id in tool_call_ids:
            related = [
                event
                for event in events
                if event.payload.get("tool_call_id") == tool_call_id
            ]
            assert len({event.step_id for event in related}) == 1
            assert related[0].step_id is not None

    asyncio.run(scenario())


def test_denied_tool_never_executes() -> None:
    async def scenario() -> None:
        executed: list[str] = []

        async def handler(arguments: DomainModel, scope: ToolExecutionScope):
            _ = arguments, scope
            executed.append("called")
            raise AssertionError("denied tool must not execute")

        provider = ScriptedModelProvider(
            (
                call_tool(
                    "apply_patch",
                    {
                        "unified_diff": (
                            "diff --git a/value.py b/value.py\n"
                            "--- a/value.py\n"
                            "+++ b/value.py\n"
                            "@@ -1 +1 @@\n"
                            "-VALUE = 1\n"
                            "+VALUE = 2\n"
                        )
                    },
                ),
                respond("The patch was not applied."),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=FakeWorkspaceRuntime(),
            tool_runtime=ToolRuntime(handlers={"apply_patch": handler}),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Denied approval",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-denied-session-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Try a patch",
            expected_session_version=session.version,
            idempotency_key="send-denied-message-0001",
        )
        waiting = await wait_for_status(service, sent.turn.id, TurnStatus.WAITING_APPROVAL)
        assert waiting.pending_approval is not None

        await service.decide_approval(
            session.id,
            waiting.id,
            waiting.pending_approval.approval_id,
            decision=ApprovalDecision.DENY,
            expected_turn_version=waiting.version,
            reason="do not modify",
            idempotency_key="deny-patch-tool-0001",
        )
        await wait_for_status(service, sent.turn.id, TurnStatus.COMPLETED)
        events = await service.list_events(session.id)

        assert executed == []
        assert any(event.type.value == "APPROVAL_DENIED" for event in events)
        observation = next(
            event.payload["observation"]
            for event in events
            if event.type.value == "OBSERVATION_RECORDED"
        )
        assert observation["status"] == "DENIED"

    asyncio.run(scenario())


def test_cancel_waiting_turn_is_terminal() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                call_tool(
                    "apply_patch",
                    {
                        "unified_diff": (
                            "diff --git a/value.py b/value.py\n"
                            "--- a/value.py\n"
                            "+++ b/value.py\n"
                            "@@ -1 +1 @@\n"
                            "-VALUE = 1\n"
                            "+VALUE = 2\n"
                        )
                    },
                ),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=Clock(),
            id_factory=ids(),
            workspace_runtime=FakeWorkspaceRuntime(),
            tool_runtime=ToolRuntime(handlers={"apply_patch": lambda _a, _s: None}),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Cancel approval",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-cancel-session-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Patch but I will cancel",
            expected_session_version=session.version,
            idempotency_key="send-cancel-message-0001",
        )
        waiting = await wait_for_status(service, sent.turn.id, TurnStatus.WAITING_APPROVAL)

        await service.cancel_turn(
            session.id,
            waiting.id,
            expected_turn_version=waiting.version,
            reason="operator stopped",
            idempotency_key="cancel-waiting-turn-0001",
        )
        cancelled = await service.get_turn(waiting.id)

        assert cancelled.status is TurnStatus.CANCELLED
        assert cancelled.pending_approval is None

    asyncio.run(scenario())
