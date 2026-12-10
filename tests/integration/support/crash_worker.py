import argparse
import asyncio
import json
import os
import threading
from functools import wraps
from pathlib import Path
from typing import Any

import uvicorn

from codeturn.adapters.artifacts.local import LocalArtifactWriter
from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.composition import create_api_app
from codeturn.config.settings import Settings
from codeturn.domain.enums import EventType
from codeturn.domain.model import ModelRequest, ModelResponse

_DATABASE_ENV = "CODETURN_CRASH_DATABASE_URL"


def _response(payload: dict[str, object]) -> ModelResponse:
    return ModelResponse(
        content=json.dumps({"schema_version": "codeturn-v1", **payload}),
        input_tokens=2,
        output_tokens=2,
    )


def _call_patch() -> ModelResponse:
    return _response(
        {
            "type": "CALL_TOOL",
            "tool_name": "apply_patch",
            "arguments": {
                "unified_diff": (
                    "diff --git a/value.py b/value.py\n"
                    "--- a/value.py\n"
                    "+++ b/value.py\n"
                    "@@ -1 +1 @@\n"
                    "-VALUE = 1\n"
                    "+VALUE = 2\n"
                )
            },
            "reason": "Change the value once",
        }
    )


def _call_unknown_tool() -> ModelResponse:
    return _response(
        {
            "type": "CALL_TOOL",
            "tool_name": "not_registered",
            "arguments": {},
            "reason": "Probe an unknown tool",
        }
    )


def _hold(name: str, barrier_dir: Path) -> None:
    barrier_dir.mkdir(parents=True, exist_ok=True)
    (barrier_dir / f"{name}.ready").write_text(str(os.getpid()), encoding="utf-8")
    threading.Event().wait()


def _append_side_effect(barrier_dir: Path) -> None:
    barrier_dir.mkdir(parents=True, exist_ok=True)
    with (barrier_dir / "side-effects.log").open("a", encoding="utf-8") as stream:
        stream.write(f"{os.getpid()}\n")


class BlockingModelProvider:
    name = "crash"
    model = "blocking"

    def __init__(self, barrier_dir: Path) -> None:
        self._barrier_dir = barrier_dir

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        _hold("model_entered", self._barrier_dir)
        raise AssertionError("unreachable")


class NeverModelProvider:
    name = "crash"
    model = "never"

    def __init__(self, barrier_dir: Path) -> None:
        self._barrier_dir = barrier_dir

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self._barrier_dir.mkdir(parents=True, exist_ok=True)
        (self._barrier_dir / "unexpected-model-call").write_text(
            str(os.getpid()),
            encoding="utf-8",
        )
        raise AssertionError("model must not be called")


class DelayedModelProvider:
    name = "crash"
    model = "delayed"

    def __init__(self, barrier_dir: Path) -> None:
        self._barrier_dir = barrier_dir

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self._barrier_dir.mkdir(parents=True, exist_ok=True)
        with (self._barrier_dir / "lease-recovery-calls.log").open(
            "a",
            encoding="utf-8",
        ) as stream:
            stream.write(f"{os.getpid()}\n")
        await asyncio.sleep(2)
        return _response(
            {
                "type": "RESPOND",
                "content": "Recovered lease competition.",
            }
        )


def _provider(
    *,
    scenario: str,
    role: str,
    barrier_dir: Path,
):
    if role == "first" and scenario in {"model_in_flight", "lease_competition"}:
        return BlockingModelProvider(barrier_dir)
    if role == "recovery" and scenario in {
        "tool_uncertain",
        "tool_terminal_without_observation",
        "artifact_corrupt",
    }:
        return NeverModelProvider(barrier_dir)
    if role == "recovery" and scenario == "lease_competition":
        return DelayedModelProvider(barrier_dir)
    if role == "first" and scenario in {
        "tool_uncertain",
        "tool_terminal_without_observation",
        "tool_checkpoint",
    }:
        return ScriptedModelProvider((_call_patch(),))
    if role == "first" and scenario == "unknown_tool":
        return ScriptedModelProvider((_call_unknown_tool(),))
    return ScriptedModelProvider(
        (
            _response(
                {
                    "type": "RESPOND",
                    "content": f"Recovered {scenario}.",
                }
            ),
        )
    )


def _patch_apply_patch(
    scenario: str,
    barrier_dir: Path,
    effect_state: dict[str, bool],
) -> None:
    original = WorkspaceGitHandlers.apply_patch

    @wraps(original)
    async def wrapped(
        self: WorkspaceGitHandlers,
        arguments: Any,
        scope: Any,
    ) -> Any:
        result = await original(self, arguments, scope)
        _append_side_effect(barrier_dir)
        effect_state["completed"] = True
        if scenario == "tool_uncertain":
            _hold("tool_effect_completed", barrier_dir)
        return result

    WorkspaceGitHandlers.apply_patch = wrapped  # type: ignore[method-assign]


def _patch_apply_event(
    scenario: str,
    barrier_dir: Path,
    effect_state: dict[str, bool],
) -> None:
    original = PostgresSessionRepository.apply_event

    @wraps(original)
    async def wrapped(
        self: PostgresSessionRepository,
        event: Any,
        **kwargs: Any,
    ) -> None:
        await original(self, event, **kwargs)
        if (
            scenario == "tool_terminal_without_observation"
            and event.type is EventType.TOOL_FINISHED
        ):
            _hold("tool_finished_event", barrier_dir)
        elif (
            scenario == "tool_checkpoint"
            and event.type is EventType.CHECKPOINT_SAVED
            and effect_state["completed"]
        ):
            _hold("tool_checkpoint_event", barrier_dir)
        elif scenario == "artifact_corrupt" and event.type is EventType.MODEL_RESPONDED:
            _hold("model_responded_event", barrier_dir)
        elif scenario == "unknown_tool" and event.type is EventType.POLICY_DECIDED:
            _hold("unknown_tool_policy", barrier_dir)

    PostgresSessionRepository.apply_event = wrapped  # type: ignore[method-assign]


def _patch_artifact_write(
    scenario: str,
    barrier_dir: Path,
) -> None:
    original = LocalArtifactWriter.write

    @wraps(original)
    def wrapped(
        self: LocalArtifactWriter,
        **kwargs: Any,
    ) -> Any:
        reference = original(self, **kwargs)
        if scenario == "artifact_orphan":
            _hold("artifact_file_written", barrier_dir)
        return reference

    LocalArtifactWriter.write = wrapped  # type: ignore[method-assign]


def _install_barriers(
    *,
    scenario: str,
    role: str,
    barrier_dir: Path,
) -> None:
    if role != "first":
        return
    effect_state = {"completed": False}
    if scenario in {
        "tool_uncertain",
        "tool_terminal_without_observation",
        "tool_checkpoint",
    }:
        _patch_apply_patch(scenario, barrier_dir, effect_state)
    if scenario in {
        "tool_terminal_without_observation",
        "tool_checkpoint",
        "artifact_corrupt",
        "unknown_tool",
    }:
        _patch_apply_event(scenario, barrier_dir, effect_state)
    if scenario == "artifact_orphan":
        _patch_artifact_write(scenario, barrier_dir)


def _settings(args: argparse.Namespace) -> Settings:
    database_url = os.environ.get(_DATABASE_ENV)
    if not database_url:
        raise RuntimeError(f"{_DATABASE_ENV} is required")
    root = args.root.resolve()
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        database_url=database_url,
        allowed_workspace_root=root / "sources",
        workspace_root=root / "workspaces",
        artifact_root=root / "artifacts",
        repository_model_cache_root=root / "model-cache",
        repository_index_root=root / "repository-index",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--role", choices=("first", "recovery"), required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--barrier-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    _install_barriers(
        scenario=args.scenario,
        role=args.role,
        barrier_dir=args.barrier_dir,
    )
    provider = _provider(
        scenario=args.scenario,
        role=args.role,
        barrier_dir=args.barrier_dir,
    )
    app = create_api_app(_settings(args), provider=provider)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
