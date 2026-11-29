import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint, validate_checkpoint_for_resume
from repairpilot.domain.enums import ArtifactKind, EventType, RunStatus
from repairpilot.domain.errors import (
    RunLeaseConflict,
    RunNotResumable,
)
from repairpilot.domain.events import AgentEvent, RunResumedPayload
from repairpilot.domain.lease import RunLease
from repairpilot.domain.run import AgentRun
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.lease_store import LeaseStore
from repairpilot.ports.run_store import RunStore
from repairpilot.ports.workspace_runtime import WorkspaceRuntime
from repairpilot.runtime.context_models import ContextSummary
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop_state import CheckpointWriter, LoopState
from repairpilot.runtime.replay import EventReplay
from repairpilot.runtime.token_estimator import TokenEstimator


class ResumableLoop(Protocol):
    async def resume(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun: ...

    async def resume_after_approval(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun: ...


class RunRecoveryService:
    def __init__(
        self,
        *,
        run_store: RunStore,
        event_store: EventStore,
        lease_store: LeaseStore,
        workspace_runtime: WorkspaceRuntime,
        artifact_store: ArtifactStore,
        loop: ResumableLoop,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        heartbeat_interval_seconds: float | None = None,
    ) -> None:
        self._run_store = run_store
        self._event_store = event_store
        self._lease_store = lease_store
        self._workspace_runtime = workspace_runtime
        self._artifact_store = artifact_store
        self._loop = loop
        self._clock = clock
        self._id_factory = id_factory
        self._heartbeat_interval_seconds = heartbeat_interval_seconds

    async def resume(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        lease_ttl_seconds: int = 60,
    ) -> AgentRun:
        run = await self._run_store.get(run_id)
        if run is None or run.status is not RunStatus.RUNNING:
            raise RunNotResumable("run is not resumable")
        checkpoint = await self._event_store.latest_checkpoint(run_id)
        if checkpoint is None:
            raise RunNotResumable("run has no checkpoint")

        events = await self._load_events(run_id)
        latest_sequence = events[-1].sequence if events else 0
        reconciled_run = run.model_copy(update={"last_event_sequence": latest_sequence})
        validate_checkpoint_for_resume(
            checkpoint,
            reconciled_run,
            persisted_event_sequence=latest_sequence,
        )

        lease = await self._lease_store.acquire(
            run_id,
            owner_id,
            now=self._clock(),
            ttl_seconds=lease_ttl_seconds,
        )
        if lease is None:
            raise RunLeaseConflict("run lease is already held")

        heartbeat_task: asyncio.Task[None] | None = None
        resume_task: asyncio.Task[AgentRun] | None = None
        lease_lost_task: asyncio.Task[bool] | None = None
        try:
            attached = await self._workspace_runtime.attach(reconciled_run.workspace_ref)
            events_after = tuple(
                event for event in events if event.sequence > checkpoint.last_event_sequence
            )
            summary = await self._load_summary(
                run_id,
                checkpoint.context_summary_artifact_id,
                source_observation_count=len(events_after),
            )
            state = EventReplay().reconstruct(checkpoint, events_after, summary)
            journal = EventJournal(
                run_id=run_id,
                event_store=self._event_store,
                clock=self._clock,
                id_factory=self._id_factory,
                start_sequence=latest_sequence,
            )
            await journal.append(
                EventType.RUN_RESUMED,
                RunResumedPayload(
                    checkpoint_id=checkpoint.checkpoint_id,
                    previous_sequence=latest_sequence,
                ),
            )
            resumed_run = reconciled_run.model_copy(
                update={
                    "workspace_ref": attached,
                    "last_event_sequence": journal.last_sequence,
                }
            )
            lease_lost = asyncio.Event()
            heartbeat_task = asyncio.create_task(
                self._heartbeat(
                    lease,
                    ttl_seconds=lease_ttl_seconds,
                    interval_seconds=self._heartbeat_interval_seconds
                    or max(lease_ttl_seconds / 3, 0.1),
                    lease_lost=lease_lost,
                )
            )
            resume_operation = (
                self._loop.resume_after_approval(
                    resumed_run,
                    state,
                    next_checkpoint_version=checkpoint.version + 1,
                )
                if state.pending_approval is not None
                and state.pending_approval.decision is not None
                else self._loop.resume(
                    resumed_run,
                    state,
                    next_checkpoint_version=checkpoint.version + 1,
                )
            )
            resume_task = asyncio.create_task(resume_operation)
            lease_lost_task = asyncio.create_task(lease_lost.wait())
            done, _ = await asyncio.wait(
                {resume_task, lease_lost_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if lease_lost_task in done:
                resume_task.cancel()
                await asyncio.gather(resume_task, return_exceptions=True)
                raise RunLeaseConflict("run lease renewal failed")
            result = await resume_task
            await self._run_store.save(result, expected_version=run.version)
            return result
        finally:
            if resume_task is not None and not resume_task.done():
                resume_task.cancel()
                await asyncio.gather(resume_task, return_exceptions=True)
            if lease_lost_task is not None:
                lease_lost_task.cancel()
                await asyncio.gather(lease_lost_task, return_exceptions=True)
            if heartbeat_task is not None:
                heartbeat_task.cancel()
                await asyncio.gather(heartbeat_task, return_exceptions=True)
            await self._lease_store.release(lease)

    async def _load_events(self, run_id: UUID) -> tuple[AgentEvent, ...]:
        events: list[AgentEvent] = []
        after = 0
        while True:
            page = await self._event_store.list_events(
                run_id,
                after_sequence=after,
                limit=100,
            )
            if not page:
                return tuple(events)
            events.extend(page)
            after = page[-1].sequence
            if len(page) < 100:
                return tuple(events)

    async def _load_summary(
        self,
        run_id: UUID,
        artifact_id: UUID | None,
        *,
        source_observation_count: int,
    ) -> ContextSummary | None:
        if artifact_id is None:
            return None
        artifacts = await self._artifact_store.list(run_id)
        reference = next(
            (item for item in artifacts if item.artifact_id == artifact_id),
            None,
        )
        if reference is None or reference.kind is not ArtifactKind.SUMMARY:
            return None
        content = await self._artifact_store.get(reference)
        text = content.decode("utf-8")
        return ContextSummary(
            text=text,
            source_observation_count=source_observation_count,
            estimated_input_tokens=TokenEstimator().estimate_text(text),
        )

    async def _heartbeat(
        self,
        lease: RunLease,
        *,
        ttl_seconds: int,
        interval_seconds: float,
        lease_lost: asyncio.Event,
    ) -> None:
        while True:
            await asyncio.sleep(interval_seconds)
            if not await self._lease_store.renew(
                lease,
                now=self._clock(),
                ttl_seconds=ttl_seconds,
            ):
                lease_lost.set()
                return


def build_checkpoint_writer(
    *,
    event_store: EventStore,
    run_store: RunStore,
) -> CheckpointWriter:
    async def write(run: AgentRun, checkpoint: Checkpoint) -> None:
        await event_store.save_checkpoint(checkpoint)
        current = await run_store.get(run.id)
        if current is None:
            await run_store.save(run, expected_version=None)
        elif run.version > current.version:
            await run_store.save(run, expected_version=current.version)

    return write
