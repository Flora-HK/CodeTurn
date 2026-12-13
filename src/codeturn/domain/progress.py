import hashlib
import json
from collections.abc import Sequence
from typing import cast
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.context_ledger import EvidenceLedger, EvidenceRecord
from codeturn.domain.enums import EventType, ToolCallStatus, ToolRisk
from codeturn.domain.event import SessionEvent


class NoProgressAssessment(DomainModel):
    reached_limit: bool
    streak: int
    step_id: UUID | None = None
    fingerprint_digest: str | None = None


class StepEvidenceNovelty(DomainModel):
    step_id: UUID
    new_files: int = Field(default=0, ge=0)
    new_symbols: int = Field(default=0, ge=0)
    new_line_ranges: int = Field(default=0, ge=0)
    new_search_hits: int = Field(default=0, ge=0)
    new_test_status: int = Field(default=0, ge=0)
    new_failures: int = Field(default=0, ge=0)
    new_decisions: int = Field(default=0, ge=0)

    @property
    def is_empty(self) -> bool:
        return not any(
            (
                self.new_files,
                self.new_symbols,
                self.new_line_ranges,
                self.new_search_hits,
                self.new_test_status,
                self.new_failures,
                self.new_decisions,
            )
        )


class EvidenceProgressAssessment(DomainModel):
    reached_gate: bool
    no_novelty_streak: int = Field(ge=0)
    latest_novelty: StepEvidenceNovelty


def assess_no_progress(
    events: Sequence[SessionEvent],
    *,
    turn_id: UUID,
    limit: int,
) -> NoProgressAssessment:
    ordered = sorted(
        (event for event in events if event.turn_id == turn_id),
        key=lambda event: event.sequence,
    )
    risks: dict[str, ToolRisk] = {}
    started: set[str] = set()
    generation = 0
    streak = 0
    previous_key: str | None = None
    previous_step_id: UUID | None = None

    for event in ordered:
        tool_call_id = event.payload.get("tool_call_id")
        if not isinstance(tool_call_id, str):
            continue
        if event.type is EventType.POLICY_DECIDED:
            risk = event.payload.get("tool_risk")
            if isinstance(risk, str):
                try:
                    risks[tool_call_id] = ToolRisk(risk)
                except ValueError:
                    pass
        elif event.type is EventType.TOOL_STARTED:
            started.add(tool_call_id)
        elif event.type is EventType.OBSERVATION_RECORDED and tool_call_id in started:
            observation_value = event.payload.get("observation")
            if not isinstance(observation_value, dict):
                continue
            observation = cast(dict[str, object], observation_value)
            status = _string(observation.get("status"))
            if (
                status == ToolCallStatus.SUCCEEDED.value
                and risks.get(tool_call_id) is ToolRisk.WRITE
                and observation.get("made_progress") is True
            ):
                generation += 1
                streak = 0
                previous_key = None
                previous_step_id = None
                continue

            fingerprint = _observation_fingerprint(observation)
            key = hashlib.sha256(
                json.dumps(
                    {
                        "tool_name": event.payload.get("tool_name"),
                        "arguments_digest": event.payload.get("arguments_digest"),
                        "workspace_generation": generation,
                        "observation": fingerprint,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            streak = streak + 1 if key == previous_key else 1
            previous_key = key
            previous_step_id = event.step_id
            if streak >= limit:
                return NoProgressAssessment(
                    reached_limit=True,
                    streak=streak,
                    step_id=event.step_id,
                    fingerprint_digest=key,
                )

    return NoProgressAssessment(
        reached_limit=False,
        streak=streak,
        step_id=previous_step_id,
        fingerprint_digest=previous_key,
    )


def _observation_fingerprint(observation: dict[str, object]) -> dict[str, object]:
    return {
        "status": observation.get("status"),
        "structured_data": observation.get("structured_data", {}),
        "artifact_refs": observation.get("artifact_refs", ()),
        "truncated": observation.get("truncated", False),
        "error_code": observation.get("error_code"),
        "made_progress": observation.get("made_progress", False),
    }


def _string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def assess_evidence_progress(
    events: Sequence[SessionEvent],
    *,
    turn_id: UUID,
    limit: int,
) -> EvidenceProgressAssessment:
    ordered_events = tuple(events)
    event_by_id = {event.event_id: event for event in ordered_events}
    ledger = EvidenceLedger.from_events(ordered_events)
    turn_records = tuple(
        record
        for record in ledger.records
        if (
            (source_event := event_by_id.get(record.source_event_id)) is not None
            and source_event.turn_id == turn_id
        )
    )
    decisions_by_step: dict[UUID, int] = {}
    for event in ordered_events:
        if event.step_id is not None and event.type in {
            EventType.APPROVAL_GRANTED,
            EventType.APPROVAL_DENIED,
        }:
            decisions_by_step[event.step_id] = decisions_by_step.get(event.step_id, 0) + 1
    records_by_step: dict[UUID, list[EvidenceRecord]] = {}
    order: list[UUID] = []
    for record in turn_records:
        if record.step_id is None:
            continue
        if record.step_id not in records_by_step:
            order.append(record.step_id)
        records_by_step.setdefault(record.step_id, []).append(record)

    seen_files: set[tuple[str, str]] = set()
    seen_symbols: set[str] = set()
    seen_ranges: list[tuple[str, int, int]] = []
    seen_search_hits: set[tuple[str, int]] = set()
    seen_failures: set[str] = set()
    last_test_status: tuple[int, tuple[str, ...]] | None = None
    novelties: list[StepEvidenceNovelty] = []
    for step_id in order:
        step_records = records_by_step[step_id]
        new_files = {
            (ref.path, ref.content_sha256)
            for record in step_records
            for ref in record.file_refs
            if (ref.path, ref.content_sha256) not in seen_files
        }
        new_symbols = {
            symbol
            for record in step_records
            for symbol in record.symbol_refs
            if symbol not in seen_symbols
        }
        new_ranges: list[tuple[str, int, int]] = []
        new_search_hits: set[tuple[str, int]] = set()
        new_failures: set[str] = set()
        test_status: tuple[int, tuple[str, ...]] | None = None
        for record in step_records:
            source_event = event_by_id.get(record.source_event_id)
            if source_event is None:
                continue
            for ref in record.file_refs:
                candidate = (ref.path, ref.start_line, ref.end_line)
                if (
                    not any(
                        path == ref.path and start <= ref.start_line and ref.end_line <= end
                        for path, start, end in seen_ranges
                    )
                    and candidate not in new_ranges
                ):
                    new_ranges.append(candidate)
                hit = (ref.path, ref.start_line)
                if (
                    record.tool_name in {"search_code", "search_repository"}
                    and hit not in seen_search_hits
                ):
                    new_search_hits.add(hit)
            if record.result_fingerprint and _failed_tool_observation(source_event):
                if record.result_fingerprint not in seen_failures:
                    new_failures.add(record.result_fingerprint)
            data = _observation_data(source_event)
            if record.tool_name == "run_tests" and isinstance(data.get("exit_code"), int):
                test_status = (
                    cast(int, data["exit_code"]),
                    tuple(_string_values(data.get("failed_tests"))),
                )
        novelties.append(
            StepEvidenceNovelty(
                step_id=step_id,
                new_files=len(new_files),
                new_symbols=len(new_symbols),
                new_line_ranges=len(new_ranges),
                new_search_hits=len(new_search_hits),
                new_test_status=int(test_status is not None and test_status != last_test_status),
                new_failures=len(new_failures),
                new_decisions=decisions_by_step.get(step_id, 0),
            )
        )
        seen_files.update(new_files)
        seen_symbols.update(new_symbols)
        seen_ranges.extend(new_ranges)
        seen_search_hits.update(new_search_hits)
        seen_failures.update(new_failures)
        if test_status is not None:
            last_test_status = test_status

    latest = novelties[-1] if novelties else StepEvidenceNovelty(step_id=UUID(int=0))
    streak = 0
    for novelty in reversed(novelties):
        if not novelty.is_empty:
            break
        streak += 1
    return EvidenceProgressAssessment(
        reached_gate=streak >= limit,
        no_novelty_streak=streak,
        latest_novelty=latest,
    )


def post_test_read_only_streak(
    events: Sequence[SessionEvent],
    *,
    turn_id: UUID,
    limit: int,
) -> bool:
    """Detect a verification loop after a successful test run."""
    ordered = tuple(
        event
        for event in sorted(events, key=lambda item: item.sequence)
        if event.turn_id == turn_id
    )
    tools_by_step: dict[UUID, list[tuple[str, str | None]]] = {}
    step_order: list[UUID] = []
    tool_step: dict[str, UUID] = {}
    for event in ordered:
        if event.step_id is None:
            continue
        tool_call_id = event.payload.get("tool_call_id")
        if event.type is EventType.POLICY_DECIDED and isinstance(tool_call_id, str):
            tool_name = event.payload.get("tool_name")
            risk = event.payload.get("tool_risk")
            if isinstance(tool_name, str):
                if event.step_id not in tools_by_step:
                    step_order.append(event.step_id)
                tools_by_step.setdefault(event.step_id, []).append(
                    (tool_name, risk if isinstance(risk, str) else None)
                )
                tool_step[tool_call_id] = event.step_id

    successful_tests: set[UUID] = set()
    for event in ordered:
        if event.type is not EventType.OBSERVATION_RECORDED:
            continue
        tool_call_id = event.payload.get("tool_call_id")
        if not isinstance(tool_call_id, str):
            continue
        observation_value = event.payload.get("observation")
        if not isinstance(observation_value, dict):
            continue
        observation = cast(dict[str, object], observation_value)
        data = observation.get("structured_data")
        if not isinstance(data, dict):
            continue
        structured_data = cast(dict[str, object], data)
        step_id = tool_step.get(tool_call_id)
        if (
            step_id is not None
            and observation.get("status") == ToolCallStatus.SUCCEEDED.value
            and structured_data.get("exit_code") == 0
            and structured_data.get("tests_failed") == 0
        ):
            successful_tests.add(step_id)

    after_success = False
    streak = 0
    for step_id in step_order:
        tools = tools_by_step[step_id]
        names = {name for name, _ in tools}
        risks = {risk for _, risk in tools}
        if step_id in successful_tests:
            after_success = True
            streak = 0
            continue
        if "run_tests" in names:
            after_success = False
            streak = 0
            continue
        if ToolRisk.WRITE.value in risks:
            after_success = False
            streak = 0
            continue
        if after_success and names and risks <= {ToolRisk.READ.value}:
            streak += 1
            if streak >= limit:
                return True
        else:
            streak = 0
    return False


def _observation_data(
    event: SessionEvent,
) -> dict[str, object]:
    value = event.payload.get("observation")
    if not isinstance(value, dict):
        return {}
    observation = cast(dict[str, object], value)
    data = observation.get("structured_data")
    return cast(dict[str, object], data) if isinstance(data, dict) else {}


def _failed_tool_observation(
    event: SessionEvent,
) -> bool:
    observation = event.payload.get("observation")
    if not isinstance(observation, dict):
        return False
    return cast(dict[str, object], observation).get("status") in {
        ToolCallStatus.FAILED.value,
        ToolCallStatus.DENIED.value,
        ToolCallStatus.UNCERTAIN.value,
    }


def _string_values(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    items = cast(list[object] | tuple[object, ...], value)
    return tuple(item for item in items if isinstance(item, str))
