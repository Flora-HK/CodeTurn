import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import Field, ValidationError, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.context_plan import ContextOmission, ContextSelection
from codeturn.domain.enums import EventType, TestStatus, ToolCallStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.tool_intent import canonical_tool_intent, merge_line_ranges
from codeturn.domain.tooling import Observation


class FileRef(DomainModel):
    path: str = Field(min_length=1, max_length=1024)
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=1, ge=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    truncated: bool = False

    @model_validator(mode="after")
    def validate_line_range(self) -> FileRef:
        if self.end_line < self.start_line:
            raise ValueError("end_line cannot precede start_line")
        return self


class TestRunFact(DomainModel):
    command: tuple[str, ...] = Field(default=(), max_length=64)
    targets: tuple[str, ...] = Field(default=(), max_length=16)
    exit_code: int
    failed_tests: tuple[str, ...] = Field(default=(), max_length=200)
    artifact_refs: tuple[UUID, ...] = Field(default=(), max_length=256)


class EvidenceRecord(DomainModel):
    evidence_id: UUID
    source_event_id: UUID
    source_event_sequence: int = Field(ge=1)
    tool_call_id: UUID
    provider_call_id: str | None = Field(default=None, max_length=256)
    step_id: UUID | None = None
    tool_name: str = Field(min_length=1, max_length=128)
    intent_key: str = Field(min_length=1, max_length=512)
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    artifact_refs: tuple[UUID, ...] = Field(default=(), max_length=256)
    file_refs: tuple[FileRef, ...] = Field(default=(), max_length=2000)
    symbol_refs: tuple[str, ...] = Field(default=(), max_length=1000)
    key_facts: tuple[str, ...] = Field(default=(), max_length=200)
    result_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    workspace_generation: int = Field(default=0, ge=0)
    created_at: datetime


class ReadLineRange(DomainModel):
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class Coverage(DomainModel):
    searched_queries: tuple[str, ...] = Field(default=(), max_length=1000)
    searched_scopes: tuple[str, ...] = Field(default=(), max_length=1000)
    patterns: tuple[str, ...] = Field(default=(), max_length=1000)
    listed_directories: tuple[str, ...] = Field(default=(), max_length=1000)
    read_files: tuple[str, ...] = Field(default=(), max_length=2000)
    read_line_ranges: tuple[ReadLineRange, ...] = Field(default=(), max_length=2000)
    inspected_symbols: tuple[str, ...] = Field(default=(), max_length=1000)
    test_runs: tuple[TestRunFact, ...] = Field(default=(), max_length=500)
    modified_files: tuple[str, ...] = Field(default=(), max_length=2000)
    known_gaps: tuple[str, ...] = Field(default=(), max_length=500)

    @classmethod
    def from_ledger(cls, ledger: EvidenceLedger) -> Coverage:
        return ledger.coverage


class EvidenceLedger(DomainModel):
    records: tuple[EvidenceRecord, ...] = Field(default=(), max_length=20_000)
    coverage: Coverage = Field(default_factory=Coverage)
    workspace_generation: int = Field(default=0, ge=0)
    source_event_range: tuple[int, int] = (0, 0)

    @classmethod
    def from_events(cls, events: tuple[SessionEvent, ...]) -> EvidenceLedger:
        decisions: dict[str, tuple[SessionEvent, dict[str, Any]]] = {}
        for event in events:
            if event.type is not EventType.DECISION_RECORDED:
                continue
            tool_call_id = event.payload.get("tool_call_id")
            if isinstance(tool_call_id, str):
                decisions[tool_call_id] = (event, event.payload)

        queries: list[str] = []
        scopes: list[str] = []
        patterns: list[str] = []
        listed_directories: list[str] = []
        read_files: list[str] = []
        read_ranges: list[ReadLineRange] = []
        symbols: list[str] = []
        test_runs: list[TestRunFact] = []
        modified_files: list[str] = []
        gaps: list[str] = []
        records: list[EvidenceRecord] = []
        workspace_generation = 0

        for event in events:
            if event.type is not EventType.OBSERVATION_RECORDED:
                continue
            payload = event.payload
            tool_call_id_text = payload.get("tool_call_id")
            if not isinstance(tool_call_id_text, str):
                continue
            decision_entry = decisions.get(tool_call_id_text)
            decision_event = decision_entry[0] if decision_entry is not None else None
            arguments = (
                _object_dict(decision_entry[1].get("arguments"))
                if decision_entry is not None
                else {}
            )
            try:
                tool_call_id = UUID(tool_call_id_text)
                observation = Observation.model_validate(payload["observation"])
            except (KeyError, ValueError, ValidationError):
                continue
            tool_name = str(payload.get("tool_name", ""))
            if not tool_name:
                continue
            data = observation.structured_data
            file_refs, data_symbols, facts = _extract_tool_facts(
                tool_name=tool_name,
                arguments=arguments,
                data=data,
                summary=observation.summary,
                truncated=observation.truncated,
                arguments_digest=str(payload.get("arguments_digest", "")),
            )
            symbols.extend(value for value in data_symbols if value not in symbols)
            if tool_name == "search_code":
                query = _text(arguments.get("query"))
                _append_unique(queries, query)
                _append_unique(
                    scopes,
                    ":".join(
                        value
                        for value in (
                            _text(arguments.get("path"), default="."),
                            _text(arguments.get("glob"), default="**/*.py"),
                        )
                        if value
                    ),
                )
                _append_unique(patterns, _text(arguments.get("glob")))
            elif tool_name in {"glob", "search_repository"}:
                _append_unique(patterns, _text(arguments.get("pattern", arguments.get("glob"))))
            elif tool_name == "list_files":
                _append_unique(
                    listed_directories,
                    _text(arguments.get("path"), default="."),
                )
                for item in _object_list(data.get("entries")):
                    path = _text(item.get("path"))
                    if path:
                        file_refs = (
                            *file_refs,
                            FileRef(
                                path=path,
                                content_sha256=_sha256_text(path),
                            ),
                        )
            elif tool_name == "read_file":
                path = _text(data.get("path", arguments.get("path")))
                start = _positive_int(data.get("start_line", arguments.get("start_line")), 1)
                end = _positive_int(data.get("end_line"), start)
                if path:
                    _append_unique(read_files, path)
                    read_ranges.append(
                        ReadLineRange(path=path, start_line=start, end_line=end)
                    )
            elif tool_name == "run_tests":
                targets = tuple(
                    value
                    for value in _string_list(arguments.get("targets"))
                )
                failed_tests = tuple(_string_list(data.get("failed_tests")))
                exit_code = _integer(data.get("exit_code"), default=1)
                test_runs.append(
                    TestRunFact(
                        command=tuple(_string_list(data.get("command"))),
                        targets=targets,
                        exit_code=exit_code,
                        failed_tests=failed_tests,
                        artifact_refs=observation.artifact_refs,
                    )
                )
            elif tool_name == "apply_patch":
                for path in _string_list(data.get("changed_paths")):
                    _append_unique(modified_files, path)
                if observation.status is ToolCallStatus.SUCCEEDED:
                    workspace_generation += 1

            if observation.status in {
                ToolCallStatus.FAILED,
                ToolCallStatus.DENIED,
                ToolCallStatus.UNCERTAIN,
            }:
                _append_unique(
                    gaps,
                    f"{tool_name} {observation.status.value.lower()}: {observation.summary}",
                )
            elif observation.truncated:
                _append_unique(
                    gaps,
                    f"{tool_name} result truncated: {observation.summary}",
                )

            records.append(
                EvidenceRecord(
                    evidence_id=event.event_id,
                    source_event_id=event.event_id,
                    source_event_sequence=event.sequence,
                    tool_call_id=tool_call_id,
                    provider_call_id=(
                        _text(decision_event.payload.get("provider_call_id"))
                        if decision_event is not None
                        else None
                    ),
                    step_id=event.step_id,
                    tool_name=tool_name,
                    intent_key=canonical_tool_intent(tool_name, arguments).intent_key,
                    arguments_digest=str(payload.get("arguments_digest", "")),
                    artifact_refs=observation.artifact_refs,
                    file_refs=_dedupe_file_refs(file_refs),
                    symbol_refs=tuple(data_symbols),
                    key_facts=tuple(facts),
                    result_fingerprint=_sha256_json(
                        {
                            "status": observation.status.value,
                            "summary": observation.summary,
                            "structured_data": observation.structured_data,
                            "artifact_refs": [
                                str(value) for value in observation.artifact_refs
                            ],
                            "truncated": observation.truncated,
                        }
                    ),
                    workspace_generation=workspace_generation,
                    created_at=event.created_at,
                )
            )

        merged_read_ranges = {
            path: merge_line_ranges(
                (item.start_line, item.end_line)
                for item in read_ranges
                if item.path == path
            )
            for path in {item.path for item in read_ranges}
        }
        coverage = Coverage(
            searched_queries=tuple(queries),
            searched_scopes=tuple(scopes),
            patterns=tuple(patterns),
            listed_directories=tuple(listed_directories),
            read_files=tuple(read_files),
            read_line_ranges=tuple(
                ReadLineRange(path=path, start_line=start, end_line=end)
                for path, ranges in merged_read_ranges.items()
                for start, end in ranges
            ),
            inspected_symbols=tuple(symbols),
            test_runs=tuple(test_runs),
            modified_files=tuple(modified_files),
            known_gaps=tuple(gaps),
        )
        return EvidenceLedger(
            records=tuple(records),
            coverage=coverage,
            workspace_generation=workspace_generation,
            source_event_range=(
                (events[0].sequence, events[-1].sequence) if events else (0, 0)
            ),
        )


class AnchorKind(StrEnum):
    GOAL = "GOAL"
    REQUEST = "REQUEST"
    CONSTRAINT = "CONSTRAINT"
    DECISION = "DECISION"


class AnchorStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    RESOLVED = "RESOLVED"
    UNKNOWN = "UNKNOWN"


class StateAnchor(DomainModel):
    kind: AnchorKind
    text: str = Field(min_length=1, max_length=200_000)
    source_event_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    status: AnchorStatus = AnchorStatus.ACTIVE


class WorkingState(DomainModel):
    schema_version: Literal["working-state-v3"] = "working-state-v3"
    original_goal: str = Field(min_length=1, max_length=8000)
    current_request: str = Field(min_length=1, max_length=200_000)
    current_phase: str = Field(min_length=1, max_length=64)
    session_goal_anchor: StateAnchor
    current_request_anchor: StateAnchor
    constraints: tuple[StateAnchor, ...] = Field(default=(), max_length=100)
    confirmed_decisions: tuple[StateAnchor, ...] = Field(default=(), max_length=100)
    modified_files: tuple[str, ...] = Field(default=(), max_length=2000)
    last_test_status: TestStatus = TestStatus.UNKNOWN
    open_gaps: tuple[str, ...] = Field(default=(), max_length=500)
    next_actions: tuple[str, ...] = Field(default=(), max_length=100)
    version: str = Field(pattern=r"^[0-9a-f]{16}$")

    @classmethod
    def from_events(
        cls,
        events: tuple[SessionEvent, ...],
        *,
        turn_id: UUID,
        ledger: EvidenceLedger | None = None,
    ) -> WorkingState:
        evidence_ledger = ledger or EvidenceLedger.from_events(events)
        user_events = tuple(
            event
            for event in events
            if event.type is EventType.USER_MESSAGE_RECORDED
            and isinstance(event.payload.get("content"), str)
        )
        raw_original_goal = (
            str(user_events[0].payload["content"]) if user_events else "Continue the session"
        )
        original_goal = (
            raw_original_goal
            if len(raw_original_goal) <= 8000
            else f"{raw_original_goal[:7999]}…"
        )
        current_event = next(
            (
                event
                for event in reversed(user_events)
                if event.turn_id == turn_id
            ),
            user_events[-1] if user_events else None,
        )
        current_request = (
            str(current_event.payload["content"])
            if current_event is not None
            else original_goal
        )
        constraints: list[StateAnchor] = []
        decisions: list[StateAnchor] = []
        for event in events:
            if event.type is EventType.USER_MESSAGE_RECORDED:
                content = event.payload.get("content")
                if isinstance(content, str):
                    for segment in _constraint_segments(content):
                        _append_anchor(
                            constraints,
                            kind=AnchorKind.CONSTRAINT,
                            text=segment,
                            event_id=event.event_id,
                        )
            for value in _string_list(event.payload.get("constraints")):
                _append_anchor(
                    constraints,
                    kind=AnchorKind.CONSTRAINT,
                    text=value,
                    event_id=event.event_id,
                )
            constraint = _text(event.payload.get("constraint"))
            if constraint:
                _append_anchor(
                    constraints,
                    kind=AnchorKind.CONSTRAINT,
                    text=constraint,
                    event_id=event.event_id,
                )
            if event.type is EventType.APPROVAL_GRANTED:
                _append_anchor(
                    decisions,
                    kind=AnchorKind.DECISION,
                    text=(
                        "operator approved tool call "
                        f"{event.payload.get('tool_call_id', '')}"
                    ),
                    event_id=event.event_id,
                )
            elif event.type is EventType.APPROVAL_DENIED:
                _append_anchor(
                    decisions,
                    kind=AnchorKind.DECISION,
                    text=(
                        "operator denied tool call "
                        f"{event.payload.get('tool_call_id', '')}"
                    ),
                    event_id=event.event_id,
                )
            elif event.payload.get("fact_source") == "user_confirmation":
                fact = _text(event.payload.get("decision", event.payload.get("content")))
                if fact:
                    _append_anchor(
                        decisions,
                        kind=AnchorKind.DECISION,
                        text=fact,
                        event_id=event.event_id,
                    )

        last_test_status = TestStatus.UNKNOWN
        if evidence_ledger.coverage.test_runs:
            last_test_status = (
                TestStatus.PASSED
                if evidence_ledger.coverage.test_runs[-1].exit_code == 0
                else TestStatus.FAILED
            )
        next_actions = tuple(
            f"resolve gap: {gap}"
            for gap in evidence_ledger.coverage.known_gaps[-5:]
        )
        without_version = {
            "original_goal": original_goal,
            "current_request": current_request,
            "current_phase": (
                events[-1].type.value if events else EventType.USER_MESSAGE_RECORDED.value
            ),
            "constraints": tuple(
                anchor.model_dump(mode="json") for anchor in constraints
            ),
            "confirmed_decisions": tuple(
                anchor.model_dump(mode="json") for anchor in decisions
            ),
            "modified_files": evidence_ledger.coverage.modified_files,
            "last_test_status": last_test_status.value,
            "open_gaps": evidence_ledger.coverage.known_gaps,
            "next_actions": next_actions,
        }
        return cls(
            original_goal=original_goal,
            current_request=current_request,
            current_phase=cast(str, without_version["current_phase"]),
            session_goal_anchor=StateAnchor(
                kind=AnchorKind.GOAL,
                text=original_goal,
                source_event_ids=(
                    (user_events[0].event_id,) if user_events else ()
                ),
                status=(
                    AnchorStatus.ACTIVE
                    if user_events
                    else AnchorStatus.UNKNOWN
                ),
            ),
            current_request_anchor=StateAnchor(
                kind=AnchorKind.REQUEST,
                text=current_request,
                source_event_ids=(
                    (current_event.event_id,) if current_event is not None else ()
                ),
                status=(
                    AnchorStatus.ACTIVE
                    if current_event is not None
                    else AnchorStatus.UNKNOWN
                ),
            ),
            constraints=tuple(constraints),
            confirmed_decisions=tuple(decisions),
            modified_files=evidence_ledger.coverage.modified_files,
            last_test_status=last_test_status,
            open_gaps=evidence_ledger.coverage.known_gaps,
            next_actions=next_actions,
            version=_sha256_json(without_version)[:16],
        )


class ContextManifest(DomainModel):
    schema_version: str = "context-ledger-v2"
    source_event_range: tuple[int, int]
    workspace_generation: int = Field(ge=0)
    working_state_version: str = Field(pattern=r"^[0-9a-f]{16}$")
    estimated_request_tokens: int = Field(ge=0)
    usable_context_tokens: int = Field(gt=0)
    context_window_utilization: float = Field(ge=0, le=1)
    selected_message_count: int = Field(ge=0)
    selected_evidence_ids: tuple[UUID, ...] = Field(default=(), max_length=20_000)
    selected_evidence_count: int = Field(ge=0)
    omitted_evidence_count: int = Field(ge=0)
    selected_candidates: tuple[ContextSelection, ...] = ()
    omitted_candidates: tuple[ContextOmission, ...] = ()
    current_request_preserved: bool = True
    tool_pairs_preserved: bool = True
    compaction_level: int = Field(default=0, ge=0, le=5)
    manifest_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


def _extract_tool_facts(
    *,
    tool_name: str,
    arguments: dict[str, Any],
    data: dict[str, Any],
    summary: str,
    truncated: bool,
    arguments_digest: str,
) -> tuple[tuple[FileRef, ...], tuple[str, ...], tuple[str, ...]]:
    if data.get("status") == "DUPLICATE_REUSED":
        duplicate_facts = tuple(_string_list(data.get("key_facts")))
        return (), (), duplicate_facts or ("duplicate evidence reused",)
    file_refs: list[FileRef] = []
    symbols: list[str] = _string_list(data.get("symbols"))
    symbol = _text(data.get("symbol"))
    _append_unique(symbols, symbol)
    facts: list[str] = []

    if tool_name == "read_file":
        path = _text(data.get("path", arguments.get("path")))
        start = _positive_int(data.get("start_line", arguments.get("start_line")), 1)
        end = _positive_int(data.get("end_line"), start)
        content = _text(data.get("content"))
        file_refs.append(
            FileRef(
                path=path,
                start_line=start,
                end_line=end,
                content_sha256=_sha256_text(content or f"{path}:{start}:{end}"),
                truncated=truncated,
            )
        )
        facts.append(f"read_file {path}:{start}-{end}")
    elif tool_name == "search_code":
        query = _text(arguments.get("query"))
        scope = _text(arguments.get("path"), default=".")
        path_glob = _text(arguments.get("glob"), default="**/*.py")
        matches = _object_list(data.get("matches"))
        for item in matches:
            path = _text(item.get("path"))
            line = _positive_int(item.get("line"), 1)
            preview = _text(item.get("preview"))
            if path:
                file_refs.append(
                    FileRef(
                        path=path,
                        start_line=line,
                        end_line=line,
                        content_sha256=_sha256_text(preview or path),
                        truncated=truncated,
                    )
                )
        facts.append(
            f"search_code query={query!r} scope={scope!r} glob={path_glob!r} "
            f"matched {len(matches)} lines"
        )
    elif tool_name == "glob":
        pattern = _text(arguments.get("pattern"))
        paths = _string_list(data.get("paths"))
        for path in paths:
            file_refs.append(FileRef(path=path, content_sha256=_sha256_text(path)))
        facts.append(f"glob pattern={pattern!r} matched {len(paths)} files")
    elif tool_name == "repository_overview":
        top_level = _string_list(data.get("top_level"))
        entry_files = _string_list(data.get("entry_files"))
        file_types = _object_dict(data.get("file_types"))
        total_files = _integer(data.get("total_files"), default=0)
        facts.append(
            f"repository_overview roots={','.join(top_level[:20])} "
            f"entries={','.join(entry_files[:20])} total_files={total_files}"
        )
        facts.append(
            "repository_overview types="
            + ",".join(f"{key}:{value}" for key, value in sorted(file_types.items()))
        )
    elif tool_name == "list_files":
        directory = _text(arguments.get("path"), default=".")
        entries = _object_list(data.get("entries"))
        facts.append(f"list_files path={directory!r} entries={len(entries)}")
    elif tool_name == "run_tests":
        command = _string_list(data.get("command"))
        targets = _string_list(arguments.get("targets"))
        exit_code = _integer(data.get("exit_code"), default=1)
        failed = data.get("tests_failed")
        facts.append(
            f"run_tests command={' '.join(command)} targets={','.join(targets)} "
            f"exit={exit_code} failed={failed if isinstance(failed, int) else 'unknown'}"
        )
    elif tool_name == "apply_patch":
        paths = _string_list(data.get("changed_paths"))
        patch_sha = _text(data.get("patch_sha256"), default=arguments_digest)
        for path in paths:
            file_refs.append(FileRef(path=path, content_sha256=patch_sha))
        facts.append(f"apply_patch paths={','.join(paths)} patch_sha256={patch_sha}")
    elif tool_name == "git_diff":
        changed_files = _integer(data.get("changed_files"), default=0)
        diff = _text(data.get("diff"))
        for line in diff.splitlines():
            if line.startswith("diff --git "):
                for path in line.removeprefix("diff --git ").split():
                    normalized = path.removeprefix("b/").removeprefix("a/")
                    file_refs.append(
                        FileRef(path=normalized, content_sha256=_sha256_text(line))
                    )
        facts.append(f"git_diff changed_files={changed_files}")
    else:
        facts.append(f"{tool_name}: {summary}")
    return tuple(file_refs), tuple(symbols), tuple(facts)


def _dedupe_file_refs(values: tuple[FileRef, ...]) -> tuple[FileRef, ...]:
    deduped: list[FileRef] = []
    seen: set[tuple[str, int, int, str]] = set()
    for item in values:
        key = (item.path, item.start_line, item.end_line, item.content_sha256)
        if key not in seen:
            deduped.append(item)
            seen.add(key)
    return tuple(deduped)


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def _append_anchor(
    values: list[StateAnchor],
    *,
    kind: AnchorKind,
    text: str,
    event_id: UUID,
) -> None:
    normalized = " ".join(text.split())
    if not normalized:
        return
    for index, anchor in enumerate(values):
        if anchor.kind is kind and anchor.text == normalized:
            if event_id not in anchor.source_event_ids:
                values[index] = anchor.model_copy(
                    update={
                        "source_event_ids": (
                            *anchor.source_event_ids,
                            event_id,
                        )
                    }
                )
            return
    values.append(
        StateAnchor(
            kind=kind,
            text=normalized,
            source_event_ids=(event_id,),
        )
    )


def _constraint_segments(value: str) -> tuple[str, ...]:
    markers = (
        "must ",
        "must not",
        "do not",
        "don't",
        "不要",
        "必须",
        "禁止",
        "不得",
        "不能",
    )
    segments = (
        segment.strip()
        for segment in value.replace("\r", "\n").replace("\n", "。").split("。")
    )
    return tuple(
        segment[:2000]
        for segment in segments
        if segment
        and any(marker in segment.casefold() for marker in markers)
    )


def _object_dict(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _object_list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    items = cast(list[object], value)
    return [cast(dict[str, Any], item) for item in items if isinstance(item, dict)]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    items = cast(list[object] | tuple[object, ...], value)
    return [item for item in items if isinstance(item, str) and item]


def _text(value: object, *, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _integer(value: object, *, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _positive_int(value: object, default: int) -> int:
    return max(_integer(value, default=default), 1)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_json(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
