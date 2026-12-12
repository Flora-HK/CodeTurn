import asyncio
import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.wiring import build_workspace_tool_handlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind, PolicyDecision
from codeturn.domain.model import ModelResponse, TextBlock, ToolCallBlock
from codeturn.runtime.tools.registry import DEFAULT_TOOL_DEFINITIONS, ToolRuntime

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 100

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class MemoryArtifactStore:
    def __init__(self) -> None:
        self.items: list[tuple[ArtifactRef, bytes]] = []
        self._ids = ids()
        self._clock = Clock()

    async def put(self, *, session_id, turn_id, kind, media_type, content):
        artifact_id = self._ids()
        reference = ArtifactRef(
            artifact_id=artifact_id,
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=__import__("hashlib").sha256(content).hexdigest(),
            storage_ref=f"{artifact_id.hex}.bin",
            created_at=self._clock(),
        )
        self.items.append((reference, content))
        return reference

    async def get(self, artifact):
        return next(content for reference, content in self.items if reference == artifact)

    async def list(self, session_id):
        return tuple(reference for reference, _ in self.items if reference.session_id == session_id)


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def make_repo(root: Path) -> None:
    repo = root / "demo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "CodeTurn Test")
    git(repo, "config", "user.email", "codeturn@example.invalid")
    (repo / "example.py").write_text("def answer() -> int:\n    return 42\n", encoding="utf-8")
    git(repo, "add", "example.py")
    git(repo, "commit", "-m", "initial")


def tool_call(name: str, arguments: dict) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {
                "type": "CALL_TOOL",
                "schema_version": "codeturn-v1",
                "tool_name": name,
                "arguments": arguments,
                "reason": f"Inspect with {name}",
            },
            ensure_ascii=False,
        ),
        input_tokens=3,
        output_tokens=2,
    )


def respond(content: str) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": content,
            },
            ensure_ascii=False,
        ),
        input_tokens=3,
        output_tokens=2,
    )


def native_tool_call(
    provider_call_id: str,
    name: str,
    arguments: dict,
) -> ModelResponse:
    return ModelResponse(
        blocks=(
            ToolCallBlock(
                provider_call_id=provider_call_id,
                tool_name=name,
                arguments=arguments,
            ),
        ),
        input_tokens=3,
        output_tokens=2,
    )


def native_tool_batch(*calls: ToolCallBlock) -> ModelResponse:
    return ModelResponse(
        blocks=calls,
        input_tokens=3,
        output_tokens=2,
    )


def native_text(content: str) -> ModelResponse:
    return ModelResponse(
        blocks=(TextBlock(text=content),),
        input_tokens=3,
        output_tokens=2,
    )


def test_project_turn_uses_read_only_tools_and_reuses_evidence(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources)
        clock = Clock()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        artifacts = MemoryArtifactStore()
        tools = ToolRuntime(
            handlers=build_workspace_tool_handlers(
                files=WorkspaceFileHandlers(workspace_runtime.handles),
                git=WorkspaceGitHandlers(
                    handles=workspace_runtime.handles,
                    artifacts=artifacts,
                ),
            )
        )
        provider = ScriptedModelProvider(
            (
                tool_call("list_files", {"path": ".", "recursive": True}),
                tool_call(
                    "search_code",
                    {"query": "return 42", "path": ".", "glob": "**/*.py"},
                ),
                tool_call("read_file", {"path": "example.py"}),
                tool_call("git_diff", {}),
                respond("The repository contains example.py with an answer function."),
                respond("The answer function returns 42."),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=clock,
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            tool_runtime=tools,
            artifact_store=artifacts,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Analyze demo",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-project-tools-0001",
        )
        await service.send_message(
            session.id,
            content="Analyze this repository",
            expected_session_version=session.version,
            idempotency_key="send-project-tools-0001",
        )
        await service.wait_for_idle()
        current = await service.get_session(session.id)
        await service.send_message(
            session.id,
            content="What does answer return?",
            expected_session_version=current.version,
            idempotency_key="send-project-tools-0002",
        )
        await service.wait_for_idle()

        events = await service.list_events(session.id)
        messages = await service.list_messages(session.id)
        stored_artifacts = await service.list_artifacts(session.id)
        assert sum(event.type.value == "TOOL_FINISHED" for event in events) == 4
        assert sum(event.type.value == "OBSERVATION_RECORDED" for event in events) == 4
        assert messages[-1].content == "The answer function returns 42."
        assert sum(
            artifact.kind is ArtifactKind.MODEL_OUTPUT
            for artifact in stored_artifacts
        ) == 6
        assert sum(
            artifact.kind is ArtifactKind.DIFF for artifact in stored_artifacts
        ) == 1
        second_request = provider.requests[-1]
        assert any(
            message.role.value == "tool" and "search_code" in message.content
            for message in second_request.messages
        )

    asyncio.run(scenario())


def test_project_write_turn_can_be_followed_by_second_turn(tmp_path: Path) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources)
        clock = Clock()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        artifacts = MemoryArtifactStore()
        definitions = tuple(
            replace(definition, decision=PolicyDecision.ALLOW)
            if definition.name == "apply_patch"
            else definition
            for definition in DEFAULT_TOOL_DEFINITIONS
        )
        tools = ToolRuntime(
            handlers=build_workspace_tool_handlers(
                files=WorkspaceFileHandlers(workspace_runtime.handles),
                git=WorkspaceGitHandlers(
                    handles=workspace_runtime.handles,
                    artifacts=artifacts,
                ),
            ),
            definitions=definitions,
        )
        provider = ScriptedModelProvider(
            (
                tool_call(
                    "apply_patch",
                    {
                        "unified_diff": (
                            "diff --git a/example.py b/example.py\n"
                            "--- a/example.py\n"
                            "+++ b/example.py\n"
                            "@@ -1,2 +1,2 @@\n"
                            " def answer() -> int:\n"
                            "-    return 42\n"
                            "+    return 43\n"
                        )
                    },
                ),
                respond("The repository was updated."),
                respond("The updated answer returns 43."),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=clock,
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            tool_runtime=tools,
            artifact_store=artifacts,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Two-turn workspace",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-two-turn-workspace-0001",
        )
        await service.send_message(
            session.id,
            content="Update the value",
            expected_session_version=session.version,
            idempotency_key="send-two-turn-workspace-0001",
        )
        await service.wait_for_idle()
        first = await service.get_session(session.id)
        assert first.workspace_ref is not None
        assert first.workspace_ref.head_commit is not None
        assert first.workspace_ref.head_commit != first.workspace_ref.base_commit

        await service.send_message(
            session.id,
            content="What value remains?",
            expected_session_version=first.version,
            idempotency_key="send-two-turn-workspace-0002",
        )
        await service.wait_for_idle()

        final = await service.get_session(session.id)
        assert final.workspace_ref is not None
        assert final.workspace_ref.generation == first.workspace_ref.generation
        assert (await service.get_turn(
            (await service.list_turns(session.id))[-1].id
        )).status.value == "COMPLETED"

    asyncio.run(scenario())


def test_project_greeting_is_answered_without_repository_tools(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources)
        clock = Clock()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        provider = ScriptedModelProvider((native_text("你好，有什么可以帮你？"),))
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=clock,
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            tool_runtime=ToolRuntime(
                handlers=build_workspace_tool_handlers(
                    files=WorkspaceFileHandlers(workspace_runtime.handles),
                    git=WorkspaceGitHandlers(
                        handles=workspace_runtime.handles,
                        artifacts=MemoryArtifactStore(),
                    ),
                )
            ),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Greeting",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-project-greeting-0001",
        )
        await service.send_message(
            session.id,
            content="你好",
            expected_session_version=session.version,
            idempotency_key="send-project-greeting-0001",
        )
        await service.wait_for_idle()

        messages = await service.list_messages(session.id)
        assert messages[-1].content == "你好，有什么可以帮你？"
        assert provider.requests[0].tools == ()

    asyncio.run(scenario())


def test_turn_records_model_decision_tool_and_observation_in_same_step(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources)
        clock = Clock()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        tools = ToolRuntime(
            handlers=build_workspace_tool_handlers(
                files=WorkspaceFileHandlers(workspace_runtime.handles),
                git=WorkspaceGitHandlers(
                    handles=workspace_runtime.handles,
                    artifacts=MemoryArtifactStore(),
                ),
            )
        )
        provider = ScriptedModelProvider(
            (
                tool_call("list_files", {"path": ".", "recursive": True}),
                tool_call("read_file", {"path": "example.py"}),
                respond("The example returns 42."),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=clock,
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            tool_runtime=tools,
            artifact_store=MemoryArtifactStore(),
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Step evidence",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-step-evidence-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Inspect the example",
            expected_session_version=session.version,
            idempotency_key="send-step-evidence-0001",
        )
        await service.wait_for_idle()

        events = tuple(
            event
            for event in await service.list_events(session.id)
            if event.turn_id == sent.turn.id
        )
        model_requests = [
            event for event in events if event.type.value == "MODEL_REQUESTED"
        ]
        assert [event.payload["step_index"] for event in model_requests] == [1, 2, 3]
        assert len({event.step_id for event in model_requests}) == 3

        for step_id in (event.step_id for event in model_requests):
            step_events = [event for event in events if event.step_id == step_id]
            types = {event.type.value for event in step_events}
            assert {
                "MODEL_REQUESTED",
                "MODEL_RESPONDED",
                "DECISION_RECORDED",
            } <= types
        tool_steps = [
            step_id
            for step_id in (event.step_id for event in model_requests)
            if any(
                event.step_id == step_id and event.type.value == "TOOL_STARTED"
                for event in events
            )
        ]
        assert len(tool_steps) == 2
        for step_id in tool_steps:
            types = {
                event.type.value for event in events if event.step_id == step_id
            }
            assert {
                "POLICY_DECIDED",
                "TOOL_STARTED",
                "TOOL_FINISHED",
                "OBSERVATION_RECORDED",
            } <= types

        assistant = next(
            event for event in events if event.type.value == "ASSISTANT_MESSAGE_RECORDED"
        )
        assert assistant.step_id == model_requests[-1].step_id

    asyncio.run(scenario())


def test_one_native_response_can_execute_multiple_tool_calls(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources)
        clock = Clock()
        workspace_runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        artifacts = MemoryArtifactStore()
        tools = ToolRuntime(
            handlers=build_workspace_tool_handlers(
                files=WorkspaceFileHandlers(workspace_runtime.handles),
                git=WorkspaceGitHandlers(
                    handles=workspace_runtime.handles,
                    artifacts=artifacts,
                ),
            )
        )
        provider = ScriptedModelProvider(
            (
                native_tool_batch(
                    ToolCallBlock(
                        provider_call_id="call-list",
                        tool_name="list_files",
                        arguments={"path": ".", "recursive": False},
                    ),
                    ToolCallBlock(
                        provider_call_id="call-read",
                        tool_name="read_file",
                        arguments={"path": "example.py"},
                    ),
                ),
                native_text("The example defines answer() and returns 42."),
            )
        )
        service = SessionService(
            repository=InMemorySessionRepository(),
            provider=provider,
            clock=clock,
            id_factory=ids(),
            workspace_runtime=workspace_runtime,
            tool_runtime=tools,
            artifact_store=artifacts,
            run_scheduled_turns=True,
        )
        session = await service.create_session(
            mode="PROJECT",
            title="Native multi tool",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-native-multi-tool-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Inspect the repository",
            expected_session_version=session.version,
            idempotency_key="send-native-multi-tool-0001",
        )
        await service.wait_for_idle()

        events = tuple(
            event
            for event in await service.list_events(session.id)
            if event.turn_id == sent.turn.id
        )
        assert sum(event.type.value == "MODEL_REQUESTED" for event in events) == 2
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 2
        assert sum(event.type.value == "OBSERVATION_RECORDED" for event in events) == 2
        decisions = [
            event for event in events if event.type.value == "DECISION_RECORDED"
        ]
        assert [event.payload["provider_call_id"] for event in decisions[:2]] == [
            "call-list",
            "call-read",
        ]
        assert len({event.step_id for event in decisions[:2]}) == 1

        final_request = provider.requests[-1]
        assistant = next(
            message
            for message in final_request.messages
            if message.role.value == "assistant" and message.tool_calls
        )
        tool_messages = [
            message
            for message in final_request.messages
            if message.role.value == "tool"
        ]
        assert [
            call.provider_call_id for call in assistant.tool_calls
        ] == ["call-list", "call-read"]
        assert [message.tool_call_id for message in tool_messages] == [
            "call-list",
            "call-read",
        ]

    asyncio.run(scenario())
