from typing import Any, cast
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.context_ledger import EvidenceLedger, EvidenceRecord
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.tool_intent import (
    CanonicalToolIntent,
    canonical_tool_intent,
)
from codeturn.domain.tooling import Observation
from codeturn.runtime.tools.projections import legacy_model_view


class ReusableEvidence:
    def __init__(
        self,
        *,
        evidence_id: UUID,
        tool_call_id: UUID,
        provider_call_id: str | None,
        intent: CanonicalToolIntent,
        summary: str,
        key_facts: tuple[str, ...],
        file_refs: tuple[dict[str, object], ...],
        artifact_refs: tuple[UUID, ...],
        result_fingerprint: str,
        model_view: dict[str, Any],
    ) -> None:
        self.evidence_id = evidence_id
        self.tool_call_id = tool_call_id
        self.provider_call_id = provider_call_id
        self.intent = intent
        self.summary = summary
        self.key_facts = key_facts
        self.file_refs = file_refs
        self.artifact_refs = artifact_refs
        self.result_fingerprint = result_fingerprint
        self.model_view = model_view

    @property
    def tool_name(self) -> str:
        return self.intent.tool_name


def find_reusable_evidence(
    events: tuple[SessionEvent, ...],
    *,
    tool_name: str,
    arguments: dict[str, Any],
    workspace_generation: int,
) -> ReusableEvidence | None:
    requested = canonical_tool_intent(tool_name, arguments)
    if not requested.deduplicable:
        return None
    ledger = EvidenceLedger.from_events(events)
    decisions = _decisions(events)
    observations = _observations(events)
    records = sorted(ledger.records, key=lambda item: item.source_event_sequence)
    complete_files = _complete_read_files(
        tuple(records),
        observations,
    )

    for record in reversed(records):
        decision = decisions.get(str(record.tool_call_id))
        observation = observations.get(str(record.tool_call_id))
        if decision is None or observation is None:
            continue
        existing_arguments = _object_dict(decision.payload.get("arguments"))
        existing = canonical_tool_intent(record.tool_name, existing_arguments)
        if not existing.deduplicable or existing.intent_key != requested.intent_key:
            continue
        if record.workspace_generation != workspace_generation:
            continue
        if _expands_truncated_result(requested, existing, observation):
            continue
        if requested.read_path is not None and requested.read_range is not None:
            record_covers_range = any(
                ref.path == requested.read_path
                and ref.start_line <= requested.read_range[0]
                and requested.read_range[1] <= ref.end_line
                for ref in record.file_refs
            )
            if (
                requested.read_path not in complete_files
                and not record_covers_range
            ):
                continue
        return _reusable(record, observation, existing)
    return None


def _reusable(
    record: EvidenceRecord,
    observation: Observation,
    intent: CanonicalToolIntent,
) -> ReusableEvidence:
    return ReusableEvidence(
        evidence_id=record.evidence_id,
        tool_call_id=record.tool_call_id,
        provider_call_id=record.provider_call_id,
        intent=intent,
        summary=observation.summary,
        key_facts=record.key_facts,
        file_refs=tuple(
            {
                "path": item.path,
                "start_line": item.start_line,
                "end_line": item.end_line,
                "content_sha256": item.content_sha256,
                "truncated": item.truncated,
            }
            for item in record.file_refs
        ),
        artifact_refs=record.artifact_refs,
        result_fingerprint=record.result_fingerprint,
        model_view=(
            observation.model_view
            if observation.model_view
            else legacy_model_view(
                record.tool_name,
                observation.model_dump(mode="json"),
            )
        ),
    )


def _expands_truncated_result(
    requested: CanonicalToolIntent,
    existing: CanonicalToolIntent,
    observation: Observation,
) -> bool:
    return (
        observation.truncated
        and requested.max_results is not None
        and existing.max_results is not None
        and requested.max_results > existing.max_results
    )


def _complete_read_files(
    records: tuple[EvidenceRecord, ...],
    observations: dict[str, Observation],
) -> set[str]:
    complete_files: set[str] = set()
    for record in records:
        if record.tool_name != "read_file":
            continue
        for ref in record.file_refs:
            observation = observations.get(str(record.tool_call_id))
            if observation is not None and not observation.truncated:
                complete_files.add(ref.path)
    return complete_files


def _decisions(events: tuple[SessionEvent, ...]) -> dict[str, SessionEvent]:
    by_tool: dict[str, SessionEvent] = {}
    for event in events:
        tool_call_id = event.payload.get("tool_call_id")
        if event.type is EventType.DECISION_RECORDED and isinstance(tool_call_id, str):
            by_tool[tool_call_id] = event
    return by_tool


def _observations(events: tuple[SessionEvent, ...]) -> dict[str, Observation]:
    by_tool: dict[str, Observation] = {}
    for event in events:
        tool_call_id = event.payload.get("tool_call_id")
        if event.type is not EventType.OBSERVATION_RECORDED or not isinstance(
            tool_call_id,
            str,
        ):
            continue
        try:
            by_tool[tool_call_id] = Observation.model_validate(
                event.payload["observation"]
            )
        except (KeyError, ValidationError):
            continue
    return by_tool


def _object_dict(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}
