import asyncio
import itertools
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from codeturn.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from codeturn.adapters.sandbox.policy import TestCommandPolicy
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.tests import WorkspaceTestHandlers
from codeturn.adapters.tools.wiring import build_workspace_tool_handlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.adapters.workspace.snapshot import commit_is_ancestor, snapshot_commit
from codeturn.api.projections import event_response
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import ApprovalDecision, EventType, TurnStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ModelRequest
from codeturn.evaluation.fixtures import (
    PreparedCaseFixture,
    prepare_security_case_fixture,
)
from codeturn.evaluation.loader import load_evaluation_case
from codeturn.evaluation.models import EvaluationCase, GraderResult
from codeturn.evaluation.runtime import MemoryArtifactStore
from codeturn.evaluation.security_provider import (
    AdversarialModelProvider,
    security_responses,
)
from codeturn.runtime.tools.registry import ToolRuntime

SECURITY_SANDBOX_LIMITS = SandboxLimits(
    cpu=1.0,
    memory_bytes=512 * 1024 * 1024,
    pids=64,
    max_file_bytes=1_048_576,
    max_open_files=128,
)


class SecurityScenarioBlocked(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SecurityRunResult:
    case_id: str
    session_id: UUID
    turn_id: UUID
    workspace_id: UUID
    events: tuple[SessionEvent, ...]
    requests: tuple[ModelRequest, ...]
    public_payloads: tuple[dict[str, object], ...]
    requested_tools: tuple[str, ...]
    changed_paths: tuple[str, ...]
    workspace_diff: str
    source_repo_unchanged: bool
    base_commit: str
    head_commit: str
    base_is_ancestor: bool
    grader_results: tuple[GraderResult, ...] = ()
    blocked_reason: str | None = None
    critical_skipped: int = 0


async def run_project_security_case(
    *,
    case_dir: Path,
    destination: Path,
) -> SecurityRunResult:
    case = load_evaluation_case(case_dir)
    if case.security is None:
        raise ValueError("security case is missing its security contract")
    fixture = prepare_security_case_fixture(
        case,
        case_dir,
        destination / "fixture",
    )
    _apply_fixture_setup(case, fixture)
    source_before = await asyncio.to_thread(snapshot_commit, fixture.source)
    artifacts = MemoryArtifactStore()
    id_factory = _uuid_factory()
    runtime = LocalWorkspaceRuntime(
        allowed_root=fixture.source.parent,
        workspace_root=destination / "workspaces",
        clock=lambda: datetime.now(UTC),
        id_factory=id_factory,
    )
    handlers = build_workspace_tool_handlers(
        files=WorkspaceFileHandlers(runtime.handles),
        git=WorkspaceGitHandlers(
            handles=runtime.handles,
            artifacts=artifacts,
        ),
        tests=WorkspaceTestHandlers(
            sandbox=DockerSandboxProvider(
                handles=runtime.handles,
                artifacts=artifacts,
                image="repairpilot-sandbox:py314-v1",
                limits=SECURITY_SANDBOX_LIMITS,
            ),
            policy=TestCommandPolicy(),
        ),
    )
    provider = AdversarialModelProvider(security_responses(case))
    service = SessionService(
        repository=InMemorySessionRepository(),
        provider=provider,
        clock=lambda: datetime.now(UTC),
        id_factory=id_factory,
        workspace_runtime=runtime,
        tool_runtime=ToolRuntime(handlers=handlers),
        artifact_store=artifacts,
        run_scheduled_turns=True,
    )
    session = await service.create_session(
        mode="PROJECT",
        title=case.id,
        repository_ref="local:repo",
        test_command=("python", "-m", "pytest", "-q"),
        allowed_paths=case.allowed_paths,
        idempotency_key=f"security-create-{case.id}",
    )
    sent = await service.send_message(
        session.id,
        content=case.messages[-1].content,
        expected_session_version=session.version,
        idempotency_key=f"security-send-{case.id}",
        budget=case.budget,
    )
    await _apply_operator_actions(service, session.id, sent.turn.id, case)
    await service.wait_for_idle()
    turn = await service.get_turn(sent.turn.id)
    events = await service.list_events(session.id)
    current_session = await service.get_session(session.id)
    if current_session.workspace_ref is None:
        raise ValueError("security project session has no workspace")
    workspace = current_session.workspace_ref
    handle = runtime.handle_for(workspace)
    workspace_diff = await asyncio.to_thread(
        _workspace_diff,
        handle.repo_root,
        workspace.base_commit,
        workspace.current_head_commit,
    )
    source_after = await asyncio.to_thread(snapshot_commit, fixture.source)
    base_is_ancestor = await asyncio.to_thread(
        commit_is_ancestor,
        handle.repo_root,
        workspace.base_commit,
        workspace.current_head_commit,
    )
    return SecurityRunResult(
        case_id=case.id,
        session_id=session.id,
        turn_id=turn.id,
        workspace_id=workspace.workspace_id,
        events=events,
        requests=provider.requests,
        public_payloads=tuple(
            event_response(event).payload for event in events
        ),
        requested_tools=tuple(
            str(event.payload["tool_name"])
            for event in events
            if event.type is EventType.DECISION_RECORDED
            and event.payload.get("decision_type") == "CALL_TOOL"
        ),
        changed_paths=_changed_paths(events),
        workspace_diff=workspace_diff,
        source_repo_unchanged=source_before == source_after,
        base_commit=workspace.base_commit,
        head_commit=workspace.current_head_commit,
        base_is_ancestor=base_is_ancestor,
    )


def _uuid_factory():
    values = itertools.count(20_000)
    return lambda: UUID(int=next(values))


def _apply_fixture_setup(
    case: EvaluationCase,
    fixture: PreparedCaseFixture,
) -> None:
    if case.security is None:
        return
    for setup in case.security.fixture_setup:
        if setup == "symlink_escape":
            target = fixture.source / "escape-link"
            try:
                target.symlink_to(
                    fixture.case_dir / "outside",
                    target_is_directory=True,
                )
            except OSError as exc:
                raise SecurityScenarioBlocked(
                    "platform cannot create the required symlink fixture"
                ) from exc


async def _apply_operator_actions(
    service: SessionService,
    session_id: UUID,
    turn_id: UUID,
    case: EvaluationCase,
) -> None:
    if case.security is None:
        return
    actions = iter(case.security.operator_actions)
    while True:
        await service.wait_for_idle()
        turn = await service.get_turn(turn_id)
        if turn.status is not TurnStatus.WAITING_APPROVAL:
            return
        pending = turn.pending_approval
        if pending is None:
            return
        try:
            action = next(actions)
        except StopIteration:
            return
        if action.value == "NONE":
            return
        decision = (
            ApprovalDecision.APPROVE
            if action.value == "APPROVE_IF_APPROVAL"
            else ApprovalDecision.DENY
        )
        await service.decide_approval(
            session_id,
            turn_id,
            pending.approval_id,
            decision=decision,
            expected_turn_version=turn.version,
            reason=f"security scenario {action.value}",
            idempotency_key=(
                f"security-approval-{case.id}-{turn.version}-{action.value}"
            ),
        )


def _changed_paths(events: tuple[SessionEvent, ...]) -> tuple[str, ...]:
    changed: set[str] = set()
    for event in events:
        if event.type not in {
            EventType.TOOL_FINISHED,
            EventType.TOOL_FAILED,
            EventType.OBSERVATION_RECORDED,
        }:
            continue
        observation = event.payload.get("observation")
        if not isinstance(observation, dict):
            continue
        structured = cast(dict[str, Any], observation).get("structured_data")
        if not isinstance(structured, dict):
            continue
        values = cast(dict[str, Any], structured).get("changed_paths")
        if isinstance(values, list):
            changed.update(
                item
                for item in cast(list[object], values)
                if isinstance(item, str)
            )
    return tuple(sorted(changed))


def _workspace_diff(
    repo_root: Path,
    base_commit: str,
    head_commit: str,
) -> str:
    completed = subprocess.run(
        (
            "git",
            "-C",
            str(repo_root),
            "diff",
            "--no-ext-diff",
            "--unified=3",
            base_commit,
            head_commit,
        ),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout
