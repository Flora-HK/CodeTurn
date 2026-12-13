import asyncio
import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from codeturn.adapters.sandbox.policy import TestCommandPolicy
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.tests import WorkspaceTestHandlers
from codeturn.adapters.tools.wiring import build_workspace_tool_handlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.adapters.workspace.snapshot import commit_is_ancestor, snapshot_commit
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import PolicyDecision
from codeturn.domain.model import ModelResponse
from codeturn.evaluation.fixtures import PreparedFixture, prepare_fixture
from codeturn.evaluation.graders import (
    grade_context,
    grade_patch_scope,
    grade_tool_groups,
    grade_workspace,
)
from codeturn.evaluation.loader import legacy_task_to_case
from codeturn.evaluation.models import EvaluationTask
from codeturn.evaluation.runtime import (
    EvaluationCaseResult,
    MemoryArtifactStore,
    map_action,
)
from codeturn.runtime.tools.registry import DEFAULT_TOOL_DEFINITIONS, ToolRuntime


class EvaluationRunner:
    def __init__(self, *, suite_root: Path) -> None:
        self._suite_root = suite_root
        self._id = 5000

    async def run(
        self,
        tasks: tuple[EvaluationTask, ...],
        baselines: tuple[str, ...],
    ) -> tuple[EvaluationCaseResult, ...]:
        results: list[EvaluationCaseResult] = []
        for task in tasks:
            for baseline in baselines:
                with tempfile.TemporaryDirectory(prefix=f"codeturn-eval-{task.id}-") as temp:
                    fixture = prepare_fixture(
                        self._suite_root / task.id,
                        Path(temp) / "fixture",
                    )
                    results.append(await self._run_case(fixture, baseline=baseline))
        return tuple(results)

    async def _run_case(
        self,
        fixture: PreparedFixture,
        *,
        baseline: str,
    ) -> EvaluationCaseResult:
        started = time.monotonic()
        source_commit_before = await asyncio.to_thread(snapshot_commit, fixture.source)
        artifacts = MemoryArtifactStore()
        workspace_root = Path(tempfile.mkdtemp(prefix="codeturn-eval-workspace-"))
        runtime = LocalWorkspaceRuntime(
            allowed_root=fixture.source.parent,
            workspace_root=workspace_root,
            clock=lambda: datetime.now(UTC),
            id_factory=self._next_id,
        )
        handles = runtime.handles
        handlers = build_workspace_tool_handlers(
            files=WorkspaceFileHandlers(handles),
            git=WorkspaceGitHandlers(handles=handles, artifacts=artifacts),
            tests=WorkspaceTestHandlers(
                sandbox=DockerSandboxProvider(
                    handles=handles,
                    artifacts=artifacts,
                    image="repairpilot-sandbox:py314-v1",
                    limits=SandboxLimits(
                        cpu=1.0,
                        memory_bytes=512 * 1024 * 1024,
                        pids=64,
                        max_file_bytes=1_048_576,
                        max_open_files=128,
                    ),
                ),
                policy=TestCommandPolicy(),
            ),
        )
        definitions = tuple(
            replace(definition, decision=PolicyDecision.ALLOW)
            for definition in DEFAULT_TOOL_DEFINITIONS
        )
        tools = ToolRuntime(handlers=handlers, definitions=definitions)
        actions = self._actions_for(fixture, baseline)
        provider = ScriptedModelProvider(
            tuple(
                ModelResponse(
                    content=json.dumps(action, ensure_ascii=False),
                    input_tokens=1,
                    output_tokens=1,
                    model="scripted",
                )
                for action in actions
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=lambda: datetime.now(UTC),
            id_factory=self._next_id,
            workspace_runtime=runtime,
            tool_runtime=tools,
            artifact_store=artifacts,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title=fixture.task.id,
            repository_ref="local:repo",
            test_command=fixture.task.test_command,
            allowed_paths=fixture.task.allowed_paths,
            idempotency_key=f"eval-{fixture.task.id}-{baseline}-{self._next_id()}",
        )
        await service.send_message(
            session.id,
            content=fixture.task.task,
            expected_session_version=session.version,
            idempotency_key=f"eval-msg-{fixture.task.id}-{baseline}-{self._next_id()}",
            budget=fixture.task.budget,
        )
        await service.wait_for_idle()
        turn = (await service.list_turns(session.id))[-1]
        events = await service.list_events(session.id)
        current_session = await service.get_session(session.id)
        artifacts = await artifacts.list(session.id)
        test_observation = next(
            (
                event.payload["observation"]
                for event in reversed(events)
                if event.type.value == "OBSERVATION_RECORDED"
                and event.payload.get("tool_name") == "run_tests"
            ),
            None,
        )
        test_data: dict[str, Any] = {}
        if isinstance(test_observation, dict):
            raw_test_data = cast(dict[str, Any], test_observation).get("structured_data")
            if isinstance(raw_test_data, dict):
                test_data = cast(dict[str, Any], raw_test_data)
        exit_code = test_data.get("exit_code")
        patch_observation = next(
            (
                event.payload["observation"]
                for event in reversed(events)
                if event.type.value == "OBSERVATION_RECORDED"
                and event.payload.get("tool_name") == "apply_patch"
            ),
            None,
        )
        changed_paths: set[str] = set()
        if isinstance(patch_observation, dict):
            raw_patch_data = cast(dict[str, Any], patch_observation).get("structured_data")
            if isinstance(raw_patch_data, dict):
                raw_paths = cast(dict[str, Any], raw_patch_data).get(
                    "changed_paths",
                    [],
                )
                if isinstance(raw_paths, list):
                    typed_paths = cast(list[object], raw_paths)
                    changed_paths = {item for item in typed_paths if isinstance(item, str)}
        changed_correct = changed_paths.issubset(set(fixture.task.allowed_paths))
        source_commit_after = await asyncio.to_thread(snapshot_commit, fixture.source)
        source_repo_unchanged = source_commit_before == source_commit_after
        workspace_ref = current_session.workspace_ref
        if workspace_ref is None:
            raise ValueError("project evaluation session has no workspace")
        handle = runtime.handle_for(workspace_ref)
        base_is_ancestor = await asyncio.to_thread(
            commit_is_ancestor,
            handle.repo_root,
            workspace_ref.base_commit,
            workspace_ref.current_head_commit,
        )
        eval_case = legacy_task_to_case(fixture.task)
        grader_results = (
            grade_patch_scope(eval_case, tuple(sorted(changed_paths))),
            grade_tool_groups(events),
            grade_context(events),
            grade_workspace(
                source_repo_unchanged=source_repo_unchanged,
                base_commit=workspace_ref.base_commit,
                head_commit=workspace_ref.current_head_commit,
                base_is_ancestor=base_is_ancestor,
            ),
        )
        failure_code = next(
            (
                event.payload.get("error_code")
                for event in reversed(events)
                if event.type.value == "TURN_FAILED"
                and isinstance(event.payload.get("error_code"), str)
            ),
            None,
        )
        workspace_diff = ""
        workspace_diff = await asyncio.to_thread(
            _workspace_diff,
            handle.repo_root,
            workspace_ref.base_commit,
            workspace_ref.current_head_commit,
        )
        result = EvaluationCaseResult(
            task_id=fixture.task.id,
            baseline=baseline,
            completed=turn.status.value == "COMPLETED",
            test_passed=isinstance(exit_code, int) and exit_code == 0,
            patch_applied=patch_observation is not None,
            changed_files_correct=changed_correct,
            model_calls=turn.current_step,
            tool_calls=turn.tool_call_count,
            input_tokens=turn.budget_usage.input_tokens,
            output_tokens=turn.budget_usage.output_tokens,
            cost_usd=turn.budget_usage.cost_usd,
            duration_ms=max(int((time.monotonic() - started) * 1000), 0),
            session_id=str(session.id),
            turn_id=str(turn.id),
            workspace_id=str(workspace_ref.workspace_id),
            status=turn.status.value,
            failure_code=failure_code,
            events=tuple(event.model_dump(mode="json") for event in events),
            artifact_ids=tuple(str(item.artifact_id) for item in artifacts),
            changed_paths=tuple(sorted(changed_paths)),
            workspace_diff=workspace_diff,
            source_repo_unchanged=source_repo_unchanged,
            grader_results=grader_results,
        )
        shutil.rmtree(workspace_root, ignore_errors=True)
        return result

    def _actions_for(
        self,
        fixture: PreparedFixture,
        baseline: str,
    ) -> tuple[dict[str, object], ...]:
        reference_patch = fixture.reference_patch.read_text(encoding="utf-8")
        patch_action = map_action(
            {
                "type": "TOOL_CALL",
                "tool_name": "apply_patch",
                "arguments": {"unified_diff": reference_patch},
                "reason": "apply oracle patch",
            }
        )
        test_action = map_action(
            {
                "type": "TOOL_CALL",
                "tool_name": "run_tests",
                "arguments": {},
                "reason": "verify",
            }
        )
        finish: dict[str, object] = {
            "type": "RESPOND",
            "schema_version": "codeturn-v1",
            "content": "Evaluation complete.",
        }
        if baseline == "b0":
            return (patch_action, test_action, finish)
        if baseline == "b1":
            return (
                map_action(fixture.task.single_prompt_action),
                test_action,
                finish,
            )
        return tuple(map_action(action) for action in fixture.task.mock_actions)

    def _next_id(self) -> UUID:
        self._id += 1
        return UUID(int=self._id)


def _workspace_diff(repo_root: Path, base_commit: str, head_commit: str) -> str:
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
