import asyncio
from uuid import UUID

from repairpilot.application.execution import ActiveRunControl, RunTaskManager
from repairpilot.runtime.cancellation import CancellationSignal

RUN_ID = UUID(int=9_001)


def test_shutdown_requests_cooperative_cancellation_before_waiting() -> None:
    async def scenario() -> None:
        control = ActiveRunControl()
        manager = RunTaskManager(
            active_control=control,
            shutdown_grace_seconds=1,
        )
        cancellation = CancellationSignal()
        control.register(RUN_ID, cancellation)
        reached_safe_point = asyncio.Event()

        async def operation() -> None:
            while not cancellation.requested:
                await asyncio.sleep(0)
            reached_safe_point.set()

        manager.spawn(RUN_ID, operation())
        await manager.shutdown()

        assert reached_safe_point.is_set()
        assert cancellation.reason == "server_shutdown"
        assert manager.active_count == 0

    asyncio.run(scenario())


def test_shutdown_cancels_task_after_grace_period() -> None:
    async def scenario() -> None:
        control = ActiveRunControl()
        manager = RunTaskManager(
            active_control=control,
            shutdown_grace_seconds=0.01,
        )
        control.register(RUN_ID, CancellationSignal())
        cancelled = asyncio.Event()

        async def operation() -> None:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        manager.spawn(RUN_ID, operation())
        await manager.shutdown()

        assert cancelled.is_set()
        assert manager.active_count == 0

    asyncio.run(scenario())
