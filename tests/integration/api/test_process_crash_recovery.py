import asyncio
import time
from contextlib import ExitStack
from pathlib import Path

import pytest

from codeturn.domain.enums import EventType, TurnStatus
from tests.integration.database.conftest import DATABASE_URL
from tests.integration.support.crash_harness import (
    ChildApp,
    RuntimeState,
    artifact_file,
    create_repository,
    expire_latest_turn_lease,
    load_runtime_state,
    side_effect_count,
    wait_for_barrier,
    wait_for_state,
    workspace_file,
)

pytestmark = pytest.mark.integration


def test_killed_model_request_retries_same_step_in_new_process(tmp_path: Path) -> None:
    create_repository(tmp_path)
    barrier_dir = tmp_path / "barriers"
    scenario = "model_in_flight"

    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        with first.client() as client:
            created = create_project_session(client, "model-crash")
            send_message(client, created, "Crash the model request")
        wait_for_barrier(barrier_dir, "model_entered", first)
        before_kill = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.event_count("MODEL_REQUESTED") == 1,
            description="persisted model request",
            child=first,
        )
        request_event = next(
            event for event in before_kill.events if event.type is EventType.MODEL_REQUESTED
        )
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    after_kill = load_state(created["id"])
    assert after_kill.latest_turn().status is TurnStatus.RUNNING
    assert after_kill.lease_owner is not None
    asyncio.run(expire_latest_turn_lease(DATABASE_URL, after_kill.latest_turn().id))

    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        completed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: (
                state.latest_turn().status is TurnStatus.COMPLETED
                and state.latest_turn().result_commit is not None
            ),
            description="model recovery completion",
            child=recovery,
        )
    finally:
        recovery.close()

    resumed = _single_event(completed, EventType.TURN_RESUMED)
    assert resumed.payload["classification"] == "RETRY_MODEL_STEP"
    assert resumed.step_id == request_event.step_id
    assert completed.event_count("MODEL_REQUESTED") == 1
    assert completed.event_count("ASSISTANT_MESSAGE_RECORDED") == 1
    assert completed.lease_owner is None

    event_count = len(completed.events)
    restart = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        time.sleep(0.2)
    finally:
        restart.close()
    terminal = load_state(created["id"])
    assert len(terminal.events) == event_count
    assert terminal.event_count("TURN_RESUMED") == 1


@pytest.mark.parametrize(
    ("scenario", "barrier_name"),
    (
        ("tool_uncertain", "tool_effect_completed"),
        ("tool_terminal_without_observation", "tool_finished_event"),
    ),
)
def test_unobserved_tool_is_never_replayed_after_process_kill(
    tmp_path: Path,
    scenario: str,
    barrier_name: str,
) -> None:
    create_repository(tmp_path)
    barrier_dir = tmp_path / "barriers"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        created = _create_and_approve_patch(first, scenario)
        wait_for_barrier(barrier_dir, barrier_name, first)
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    before_recovery = load_state(created["id"])
    assert side_effect_count(barrier_dir) == 1
    assert before_recovery.event_count("TOOL_STARTED") == 1
    asyncio.run(
        expire_latest_turn_lease(DATABASE_URL, before_recovery.latest_turn().id)
    )

    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        failed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: (
                state.latest_turn().status is TurnStatus.FAILED
                and state.latest_turn().result_commit is not None
            ),
            description="uncertain tool recovery",
            child=recovery,
        )
    finally:
        recovery.close()

    turn = failed.latest_turn()
    assert turn.failure_code == "TOOL_RESULT_UNCERTAIN"
    assert side_effect_count(barrier_dir) == 1
    assert failed.event_count("TOOL_STARTED") == 1
    assert failed.event_count("OBSERVATION_RECORDED") == 0
    assert _process_resume_events(failed) == []
    assert not (barrier_dir / "unexpected-model-call").exists()
    assert failed.lease_owner is None
    assert workspace_file(tmp_path, failed.session, "value.py").read_text(
        encoding="utf-8"
    ) == "VALUE = 2\n"


def test_completed_tool_checkpoint_is_reused_after_process_kill(tmp_path: Path) -> None:
    create_repository(tmp_path)
    barrier_dir = tmp_path / "barriers"
    scenario = "tool_checkpoint"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        created = _create_and_approve_patch(first, scenario)
        wait_for_barrier(barrier_dir, "tool_checkpoint_event", first)
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    before_recovery = load_state(created["id"])
    assert before_recovery.event_count("TOOL_STARTED") == 1
    assert before_recovery.event_count("OBSERVATION_RECORDED") == 1
    checkpoint_ids = {
        checkpoint.checkpoint_id for checkpoint in before_recovery.checkpoints
    }
    asyncio.run(
        expire_latest_turn_lease(DATABASE_URL, before_recovery.latest_turn().id)
    )

    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        completed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: (
                state.latest_turn().status is TurnStatus.COMPLETED
                and state.latest_turn().result_commit is not None
            ),
            description="completed tool recovery",
            child=recovery,
        )
    finally:
        recovery.close()

    resumed = _single_process_resume(completed)
    assert resumed.payload["classification"] == "SAFE_TO_CONTINUE"
    assert resumed.payload["resume_action"] == "CONTINUE"
    assert side_effect_count(barrier_dir) == 1
    assert completed.event_count("TOOL_STARTED") == 1
    assert completed.event_count("OBSERVATION_RECORDED") == 1
    assert checkpoint_ids <= {
        checkpoint.checkpoint_id for checkpoint in completed.checkpoints
    }
    assert completed.lease_owner is None
    assert workspace_file(tmp_path, completed.session, "value.py").read_text(
        encoding="utf-8"
    ) == "VALUE = 2\n"


def test_artifact_file_before_model_event_is_not_treated_as_success(tmp_path: Path) -> None:
    barrier_dir = tmp_path / "barriers"
    scenario = "artifact_orphan"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        with first.client() as client:
            created = create_chat_session(client, "artifact-orphan")
            send_message(client, created, "Persist an orphan artifact")
        wait_for_barrier(barrier_dir, "artifact_file_written", first)
        before_kill = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.event_count("MODEL_REQUESTED") == 1,
            description="artifact write boundary",
            child=first,
        )
        request_event = next(
            event for event in before_kill.events if event.type is EventType.MODEL_REQUESTED
        )
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    after_kill = load_state(created["id"])
    assert after_kill.event_count("MODEL_RESPONDED") == 0
    assert after_kill.artifacts == ()
    asyncio.run(expire_latest_turn_lease(DATABASE_URL, after_kill.latest_turn().id))
    session_artifacts = tmp_path / "artifacts" / str(created["id"])
    assert tuple(session_artifacts.glob("*.bin"))

    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        completed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.latest_turn().status is TurnStatus.COMPLETED,
            description="orphan artifact recovery",
            child=recovery,
        )
    finally:
        recovery.close()

    resumed = _single_event(completed, EventType.TURN_RESUMED)
    assert resumed.payload["classification"] == "RETRY_MODEL_STEP"
    assert resumed.step_id == request_event.step_id
    assert completed.event_count("MODEL_REQUESTED") == 1
    assert completed.event_count("MODEL_RESPONDED") == 1
    assert len(completed.artifacts) == 1
    assert completed.messages[-1].role.value == "ASSISTANT"


def test_corrupt_model_artifact_after_process_kill_fails_checkpoint_invalid(
    tmp_path: Path,
) -> None:
    barrier_dir = tmp_path / "barriers"
    scenario = "artifact_corrupt"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        with first.client() as client:
            created = create_chat_session(client, "artifact-corrupt")
            send_message(client, created, "Persist a model artifact")
        wait_for_barrier(barrier_dir, "model_responded_event", first)
        before_kill = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.event_count("MODEL_RESPONDED") == 1,
            description="model response event",
            child=first,
        )
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    artifact = next(item for item in before_kill.artifacts if item.kind == "MODEL_OUTPUT")
    path = artifact_file(tmp_path, before_kill.session.id, artifact)
    path.write_bytes(b"corrupted")
    asyncio.run(
        expire_latest_turn_lease(DATABASE_URL, before_kill.latest_turn().id)
    )

    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        failed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.latest_turn().status is TurnStatus.FAILED,
            description="corrupt artifact recovery",
            child=recovery,
        )
    finally:
        recovery.close()

    resumed = _single_event(failed, EventType.TURN_RESUMED)
    assert resumed.payload["resume_action"] == "REPLAY_MODEL_OUTPUT"
    assert failed.latest_turn().failure_code == "CHECKPOINT_INVALID"
    assert failed.event_count("MODEL_REQUESTED") == 1
    assert failed.event_count("MODEL_RESPONDED") == 1
    assert not (barrier_dir / "unexpected-model-call").exists()
    assert all(message.role.value != "ASSISTANT" for message in failed.messages)


def test_unknown_tool_is_not_started_or_replayed_after_process_kill(
    tmp_path: Path,
) -> None:
    create_repository(tmp_path)
    barrier_dir = tmp_path / "barriers"
    scenario = "unknown_tool"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        with first.client() as client:
            created = create_project_session(client, "unknown-tool")
            send_message(client, created, "Try an unknown tool")
        wait_for_barrier(barrier_dir, "unknown_tool_policy", first)
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    after_kill = load_state(created["id"])
    asyncio.run(expire_latest_turn_lease(DATABASE_URL, after_kill.latest_turn().id))
    recovery = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        completed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: (
                state.latest_turn().status is TurnStatus.COMPLETED
                and state.latest_turn().result_commit is not None
            ),
            description="unknown tool recovery",
            child=recovery,
        )
    finally:
        recovery.close()

    policies = [
        event for event in completed.events if event.type is EventType.POLICY_DECIDED
    ]
    assert len(policies) == 1
    assert policies[0].payload["reason_code"] == "TOOL_NOT_FOUND"
    assert completed.event_count("TOOL_STARTED") == 0
    assert side_effect_count(barrier_dir) == 0
    assert completed.lease_owner is None


def test_lease_expiry_and_recovery_competition_have_single_owner(tmp_path: Path) -> None:
    barrier_dir = tmp_path / "barriers"
    scenario = "lease_competition"
    first = ChildApp.start(
        scenario=scenario,
        role="first",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        with first.client() as client:
            created = create_chat_session(client, "lease-competition")
            send_message(client, created, "Compete after lease expiry")
        wait_for_barrier(barrier_dir, "model_entered", first)
        running = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.event_count("MODEL_REQUESTED") == 1,
            description="lease holder model request",
            child=first,
        )
        turn_id = running.latest_turn().id
        exit_code = first.kill()
        assert exit_code != 0
    finally:
        first.close()

    after_kill = load_state(created["id"])
    assert after_kill.lease_owner is not None

    blocked = ChildApp.start(
        scenario=scenario,
        role="recovery",
        root=tmp_path,
        barrier_dir=barrier_dir,
        database_url=DATABASE_URL,
    )
    try:
        time.sleep(0.5)
    finally:
        blocked.stop()
    unexpired = load_state(created["id"])
    assert unexpired.event_count("TURN_RESUMED") == 0
    assert unexpired.latest_turn().status is TurnStatus.RUNNING

    asyncio.run(expire_latest_turn_lease(DATABASE_URL, turn_id))
    with ExitStack() as stack:
        left = stack.enter_context(
            ChildApp.start(
                scenario=scenario,
                role="recovery",
                root=tmp_path,
                barrier_dir=barrier_dir,
                database_url=DATABASE_URL,
            )
        )
        right = stack.enter_context(
            ChildApp.start(
                scenario=scenario,
                role="recovery",
                root=tmp_path,
                barrier_dir=barrier_dir,
                database_url=DATABASE_URL,
            )
        )
        completed = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.latest_turn().status is TurnStatus.COMPLETED,
            description="lease recovery competition",
            child=left if left.process.poll() is None else right,
            timeout=45,
        )

    assert completed.event_count("TURN_RESUMED") == 1
    assert completed.event_count("ASSISTANT_MESSAGE_RECORDED") == 1
    assert completed.lease_owner is None
    call_log = barrier_dir / "lease-recovery-calls.log"
    assert len(call_log.read_text(encoding="utf-8").splitlines()) == 1


def create_project_session(client, scenario: str) -> dict:
    response = client.post(
        "/api/v1/sessions",
        headers={"Idempotency-Key": f"create-project-{scenario}-0001"},
        json={
            "mode": "PROJECT",
            "title": f"Crash recovery {scenario}",
            "repository_path": "demo",
            "test_command": ["python", "-m", "pytest", "-q"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_chat_session(client, scenario: str) -> dict:
    response = client.post(
        "/api/v1/sessions",
        headers={"Idempotency-Key": f"create-chat-{scenario}-0001"},
        json={"mode": "CHAT", "title": f"Crash recovery {scenario}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def send_message(client, session: dict, content: str) -> None:
    response = client.post(
        f"/api/v1/sessions/{session['id']}/messages",
        headers={"Idempotency-Key": f"send-{session['id']}-0001"},
        json={
            "content": content,
            "expected_session_version": session["version"],
        },
    )
    assert response.status_code == 202, response.text


def _create_and_approve_patch(child: ChildApp, scenario: str) -> dict:
    with child.client() as client:
        created = create_project_session(client, scenario)
        send_message(client, created, "Apply the patch once")
        waiting = wait_for_state(
            DATABASE_URL,
            created["id"],
            lambda state: state.latest_turn().status is TurnStatus.WAITING_APPROVAL,
            description="tool approval request",
            child=child,
        )
        pending = waiting.latest_turn().pending_approval
        assert pending is not None
        response = client.post(
            f"/api/v1/sessions/{created['id']}/approvals/{pending.approval_id}",
            headers={"Idempotency-Key": f"approve-{scenario}-0001"},
            json={
                "decision": "APPROVE",
                "expected_turn_version": waiting.latest_turn().version,
                "reason": "B01 crash test approval",
            },
        )
        assert response.status_code == 202, response.text
    return created


def _single_event(state: RuntimeState, event_type: EventType):
    matches = [event for event in state.events if event.type is event_type]
    assert len(matches) == 1
    return matches[0]


def _process_resume_events(state: RuntimeState):
    return [
        event
        for event in state.events
        if event.type is EventType.TURN_RESUMED
        and event.payload.get("resume_kind") == "PROCESS_RECOVERY"
    ]


def _single_process_resume(state: RuntimeState):
    matches = _process_resume_events(state)
    assert len(matches) == 1
    return matches[0]


def load_state(session_id: str) -> RuntimeState:
    from uuid import UUID

    return asyncio.run(load_runtime_state(DATABASE_URL, UUID(session_id)))
