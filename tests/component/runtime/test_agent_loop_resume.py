import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction
from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.enums import AcceptanceKind, EventType, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import InvalidTransition
from repairpilot.domain.events import EmptyPayload, RunCreatedPayload
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun, transition_run
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.loop_state import LoopState
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def incrementing_ids() -> Callable[[], UUID]:
    value = 100

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


async def verified(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.NON_TEST,
        test_status=RunTestStatus.UNKNOWN,
    )


async def running_run_with_events() -> tuple[AgentRun, InMemoryEventStore]:
    run = make_run()
    store = InMemoryEventStore()
    journal = EventJournal(
        run_id=run.id,
        event_store=store,
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    await journal.append(
        EventType.RUN_CREATED,
        RunCreatedPayload(spec=run.spec, budget=run.budget),
    )
    await journal.append(EventType.RUN_STARTED, EmptyPayload())
    running = transition_run(
        run,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=run.version,
    ).model_copy(
        update={
            "last_event_sequence": 2,
            "budget_usage": BudgetUsage(steps_completed=1, input_tokens=1, output_tokens=1),
        }
    )
    return running, store


def test_agent_loop_resume_starts_at_existing_sequence() -> None:
    async def scenario() -> None:
        running, store = await running_run_with_events()
        provider = ScriptedModelProvider(
            (
                ModelResponse(
                    content=FinishAction(summary="done").model_dump_json(),
                    input_tokens=1,
                    output_tokens=1,
                ),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.resume(
            running,
            LoopState(
                observations=(),
                records=(),
                context_summary=None,
                context_summary_artifact_id=None,
                completed_tool_call_ids=frozenset(),
                last_test_status=RunTestStatus.UNKNOWN,
            ),
        )
        events = await store.list_events(result.id)

        assert result.status is RunStatus.COMPLETED
        assert events[2].type == "MODEL_REQUESTED"
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))

    asyncio.run(scenario())


def test_resume_terminal_run_is_rejected() -> None:
    async def scenario() -> None:
        running, store = await running_run_with_events()
        terminal = running.model_copy(
            update={
                "status": RunStatus.CANCELLED,
                "completed_at": NOW,
            }
        )
        loop = AgentLoop(
            provider=ScriptedModelProvider(()),
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        with pytest.raises(InvalidTransition):
            await loop.resume(terminal, LoopState.empty())

    asyncio.run(scenario())
