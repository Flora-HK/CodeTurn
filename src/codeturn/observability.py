from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from math import ceil, floor
from threading import Lock
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent


class LatencyStats(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    p50_ms: float | None = None
    p95_ms: float | None = None


class HttpMetricsSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requests_total: int = Field(ge=0)
    responses_by_status: dict[str, int]
    latency_ms: LatencyStats


class TurnMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total: int = Field(ge=0)
    queued: int = Field(ge=0)
    running: int = Field(ge=0)
    completed: int = Field(ge=0)
    failed: int = Field(ge=0)
    cancelled: int = Field(ge=0)


class ModelMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requests: int = Field(ge=0)
    responses: int = Field(ge=0)
    errors: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal = Field(ge=0)
    latency_ms: LatencyStats


class ToolMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    started: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    invalid_arguments: int = Field(ge=0)
    timeouts: int = Field(ge=0)
    latency_ms: LatencyStats


class ApprovalMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requested: int = Field(ge=0)
    granted: int = Field(ge=0)
    denied: int = Field(ge=0)
    pending: int = Field(ge=0)
    wait_ms: LatencyStats


class ContextMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    compactions_started: int = Field(ge=0)
    compactions_completed: int = Field(ge=0)
    compaction_failures: int = Field(ge=0)
    budget_exhaustions: int = Field(ge=0)
    selected_candidates: int = Field(ge=0)
    omitted_candidates: int = Field(ge=0)
    reactive_rebuilds: int = Field(ge=0)


class MemoryMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    admitted: int = Field(ge=0)
    revoked: int = Field(ge=0)


class BudgetMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    exhaustions_by_kind: dict[str, int]
    no_progress_stops: int = Field(ge=0)


class RepositoryMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index_builds_started: int = Field(ge=0)
    index_builds_ready: int = Field(ge=0)
    index_builds_failed: int = Field(ge=0)
    index_files: int = Field(ge=0)
    index_chunks: int = Field(ge=0)
    cache_reuses: int = Field(ge=0)
    incremental_updates: int = Field(ge=0)
    rebuilds: int = Field(ge=0)
    searches: int = Field(ge=0)
    hits: int = Field(ge=0)
    no_results: int = Field(ge=0)
    degraded: int = Field(ge=0)
    invalid_references: int = Field(ge=0)
    candidate_counts: dict[str, int]
    missing_channels: dict[str, int]
    query_latency_ms: LatencyStats


class EventMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    turns: TurnMetrics
    models: ModelMetrics
    tools: ToolMetrics
    approvals: ApprovalMetrics
    context: ContextMetrics
    memory: MemoryMetrics
    budgets: BudgetMetrics
    repository: RepositoryMetrics


def project_event_metrics(events: Sequence[SessionEvent]) -> EventMetrics:
    ordered = sorted(
        events,
        key=lambda event: (event.created_at, str(event.session_id), event.sequence),
    )
    queued_turns: set[UUID] = set()
    started_turns: set[UUID] = set()
    completed_turns: set[UUID] = set()
    failed_turns: set[UUID] = set()
    cancelled_turns: set[UUID] = set()

    model_requests = 0
    model_responses = 0
    model_errors = 0
    input_tokens = 0
    output_tokens = 0
    cost_usd = Decimal("0")
    model_started_at: dict[UUID, deque[datetime]] = defaultdict(deque)
    model_latencies: list[float] = []

    tools_started = 0
    tools_succeeded = 0
    tools_failed = 0
    invalid_arguments = 0
    tool_timeouts = 0
    tool_started_at: dict[str, datetime] = {}
    tool_latencies: list[float] = []

    approvals_requested = 0
    approvals_granted = 0
    approvals_denied = 0
    approval_started_at: dict[str, datetime] = {}
    approval_wait_times: list[float] = []

    compactions_started = 0
    compactions_completed = 0
    compaction_failures = 0
    budget_exhaustions = 0
    selected_candidates = 0
    omitted_candidates = 0
    reactive_rebuilds = 0
    memory_admitted = 0
    memory_revoked = 0
    budget_exhaustions_by_kind: Counter[str] = Counter()
    no_progress_stops = 0
    index_builds_started = 0
    index_builds_ready = 0
    index_builds_failed = 0
    index_files = 0
    index_chunks = 0
    index_decisions: Counter[str] = Counter()
    repository_searches = 0
    repository_hits = 0
    repository_no_results = 0
    repository_degraded = 0
    invalid_references = 0
    candidate_counts: Counter[str] = Counter()
    missing_channels: Counter[str] = Counter()
    repository_query_latencies: list[float] = []

    for event in ordered:
        turn_id = event.turn_id
        if turn_id is not None:
            if event.type is EventType.TURN_QUEUED:
                queued_turns.add(turn_id)
            elif event.type is EventType.TURN_STARTED:
                started_turns.add(turn_id)
            elif event.type is EventType.TURN_COMPLETED:
                completed_turns.add(turn_id)
            elif event.type is EventType.TURN_FAILED:
                failed_turns.add(turn_id)
            elif event.type is EventType.TURN_CANCELLED:
                cancelled_turns.add(turn_id)

        if event.type is EventType.MODEL_REQUESTED and turn_id is not None:
            model_requests += 1
            model_started_at[turn_id].append(event.created_at)
        elif event.type is EventType.MODEL_RESPONDED:
            model_responses += 1
            input_tokens += _non_negative_int(event.payload.get("input_tokens"))
            output_tokens += _non_negative_int(event.payload.get("output_tokens"))
            cost_usd += _decimal(event.payload.get("cost_usd"))
            if turn_id is not None and model_started_at[turn_id]:
                started_at = model_started_at[turn_id].popleft()
                model_latencies.append(_duration_ms(started_at, event.created_at))
        elif event.type is EventType.TOOL_STARTED:
            tools_started += 1
            tool_call_id = event.payload.get("tool_call_id")
            if isinstance(tool_call_id, str):
                tool_started_at[tool_call_id] = event.created_at
        elif event.type is EventType.TOOL_FINISHED:
            tools_succeeded += 1
            _record_tool_latency(event, tool_started_at, tool_latencies)
        elif event.type is EventType.TOOL_FAILED:
            tools_failed += 1
            observation = event.payload.get("observation")
            error_code = (
                cast(dict[str, Any], observation).get("error_code")
                if isinstance(observation, dict)
                else None
            )
            if error_code == "TOOL_TIMEOUT":
                tool_timeouts += 1
            _record_tool_latency(event, tool_started_at, tool_latencies)
        elif event.type is EventType.POLICY_DECIDED:
            if event.payload.get("reason_code") == "TOOL_ARGUMENT_INVALID":
                invalid_arguments += 1
        elif event.type is EventType.APPROVAL_REQUESTED:
            approvals_requested += 1
            tool_call_id = event.payload.get("tool_call_id")
            if isinstance(tool_call_id, str):
                approval_started_at[tool_call_id] = event.created_at
        elif event.type in {EventType.APPROVAL_GRANTED, EventType.APPROVAL_DENIED}:
            if event.type is EventType.APPROVAL_GRANTED:
                approvals_granted += 1
            else:
                approvals_denied += 1
            tool_call_id = event.payload.get("tool_call_id")
            if isinstance(tool_call_id, str) and tool_call_id in approval_started_at:
                approval_wait_times.append(
                    _duration_ms(approval_started_at.pop(tool_call_id), event.created_at)
                )
        elif event.type is EventType.CONTEXT_COMPACTION_STARTED:
            compactions_started += 1
        elif event.type is EventType.CONTEXT_COMPACTED:
            compactions_completed += 1
        elif event.type is EventType.REPOSITORY_INDEX_STARTED:
            index_builds_started += 1
        elif event.type is EventType.REPOSITORY_INDEX_READY:
            index_builds_ready += 1
            index_files += _non_negative_int(event.payload.get("file_count"))
            index_chunks += _non_negative_int(event.payload.get("chunk_count"))
            decision = event.payload.get("decision")
            if isinstance(decision, str):
                index_decisions[decision] += 1
        elif event.type is EventType.REPOSITORY_INDEX_FAILED:
            index_builds_failed += 1
        elif event.type is EventType.REPOSITORY_SEARCH_PERFORMED:
            repository_searches += 1
            repository_hits += _non_negative_int(event.payload.get("hit_count"))
            repository_no_results += int(event.payload.get("no_result") is True)
            invalid_references += _non_negative_int(
                event.payload.get("invalid_reference_count")
            )
            repository_query_latencies.append(
                float(_non_negative_int(event.payload.get("duration_ms")))
            )
            counts = event.payload.get("candidate_counts")
            if isinstance(counts, dict):
                for name, value in cast(dict[str, Any], counts).items():
                    candidate_counts[name] += _non_negative_int(value)
        elif event.type is EventType.REPOSITORY_SEARCH_DEGRADED:
            repository_degraded += 1
            missing = event.payload.get("missing_channels")
            if isinstance(missing, list):
                for channel in cast(list[Any], missing):
                    if isinstance(channel, str):
                        missing_channels[channel] += 1

        if event.type is EventType.MODEL_REQUESTED:
            manifest = event.payload.get("context_manifest")
            if isinstance(manifest, dict):
                manifest_payload = cast(dict[str, Any], manifest)
                selected = _candidate_count(
                    manifest_payload,
                    "selected_candidate_count",
                    "selected_candidates",
                )
                omitted = _candidate_count(
                    manifest_payload,
                    "omitted_candidate_count",
                    "omitted_candidates",
                )
                selected_candidates += selected
                omitted_candidates += omitted
                manifest_reason = manifest_payload.get("request_reason")
            else:
                manifest_reason = None
            request_reason = event.payload.get("request_reason", manifest_reason)
            if request_reason == "REACTIVE_REBUILD":
                reactive_rebuilds += 1
        elif event.type is EventType.MEMORY_ADMITTED:
            memory_admitted += 1
        elif event.type is EventType.MEMORY_REVOKED:
            memory_revoked += 1

        if event.type is EventType.TURN_FAILED:
            error_code = event.payload.get("error_code")
            if error_code in {"MODEL_ERROR", "MODEL_TIMEOUT"}:
                model_errors += 1
            elif error_code == "CONTEXT_COMPACTION_FAILED":
                compaction_failures += 1
            elif error_code == "BUDGET_EXHAUSTED":
                budget_exhaustions += 1
                budget_kind = event.payload.get("budget_kind")
                if isinstance(budget_kind, str) and budget_kind in {
                    "STEPS",
                    "TOOL_CALLS",
                    "COST_USD",
                    "WALL_TIME",
                }:
                    budget_exhaustions_by_kind[budget_kind] += 1
            elif error_code == "NO_PROGRESS":
                no_progress_stops += 1

    terminal_turns = completed_turns | failed_turns | cancelled_turns
    return EventMetrics(
        turns=TurnMetrics(
            total=len(queued_turns),
            queued=max(len(queued_turns) - len(started_turns), 0),
            running=max(len(started_turns - terminal_turns), 0),
            completed=len(completed_turns),
            failed=len(failed_turns),
            cancelled=len(cancelled_turns),
        ),
        models=ModelMetrics(
            requests=model_requests,
            responses=model_responses,
            errors=model_errors,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_stats(model_latencies),
        ),
        tools=ToolMetrics(
            started=tools_started,
            succeeded=tools_succeeded,
            failed=tools_failed,
            invalid_arguments=invalid_arguments,
            timeouts=tool_timeouts,
            latency_ms=latency_stats(tool_latencies),
        ),
        approvals=ApprovalMetrics(
            requested=approvals_requested,
            granted=approvals_granted,
            denied=approvals_denied,
            pending=max(approvals_requested - approvals_granted - approvals_denied, 0),
            wait_ms=latency_stats(approval_wait_times),
        ),
        context=ContextMetrics(
            compactions_started=compactions_started,
            compactions_completed=compactions_completed,
            compaction_failures=compaction_failures,
            budget_exhaustions=budget_exhaustions,
            selected_candidates=selected_candidates,
            omitted_candidates=omitted_candidates,
            reactive_rebuilds=reactive_rebuilds,
        ),
        memory=MemoryMetrics(
            admitted=memory_admitted,
            revoked=memory_revoked,
        ),
        budgets=BudgetMetrics(
            exhaustions_by_kind=dict(sorted(budget_exhaustions_by_kind.items())),
            no_progress_stops=no_progress_stops,
        ),
        repository=RepositoryMetrics(
            index_builds_started=index_builds_started,
            index_builds_ready=index_builds_ready,
            index_builds_failed=index_builds_failed,
            index_files=index_files,
            index_chunks=index_chunks,
            cache_reuses=index_decisions["REUSE"],
            incremental_updates=index_decisions["INCREMENTAL"],
            rebuilds=index_decisions["REBUILD"],
            searches=repository_searches,
            hits=repository_hits,
            no_results=repository_no_results,
            degraded=repository_degraded,
            invalid_references=invalid_references,
            candidate_counts=dict(sorted(candidate_counts.items())),
            missing_channels=dict(sorted(missing_channels.items())),
            query_latency_ms=latency_stats(repository_query_latencies),
        ),
    )


def _candidate_count(
    manifest: dict[str, Any],
    count_key: str,
    collection_key: str,
) -> int:
    count = manifest.get(count_key)
    if isinstance(count, int) and not isinstance(count, bool):
        return max(count, 0)
    candidates = manifest.get(collection_key)
    return (
        len(cast(Sequence[object], candidates))
        if isinstance(candidates, (list, tuple))
        else 0
    )


class HttpMetrics:
    def __init__(self, *, capacity: int = 4096) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self._lock = Lock()
        self._requests_total = 0
        self._responses_by_status: Counter[int] = Counter()
        self._latencies_ms: deque[float] = deque(maxlen=capacity)

    def record_request(self, *, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self._requests_total += 1
            self._responses_by_status[status_code] += 1
            self._latencies_ms.append(max(duration_ms, 0))

    def snapshot(self) -> HttpMetricsSnapshot:
        with self._lock:
            latencies = sorted(self._latencies_ms)
            statuses = {
                str(status): count
                for status, count in sorted(self._responses_by_status.items())
            }
            return HttpMetricsSnapshot(
                requests_total=self._requests_total,
                responses_by_status=statuses,
                latency_ms=latency_stats(latencies),
            )


def latency_stats(values: Iterable[float]) -> LatencyStats:
    ordered = sorted(values)
    return LatencyStats(
        p50_ms=_percentile(ordered, 0.50),
        p95_ms=_percentile(ordered, 0.95),
    )


def _record_tool_latency(
    event: SessionEvent,
    started_at: dict[str, datetime],
    latencies: list[float],
) -> None:
    tool_call_id = event.payload.get("tool_call_id")
    if not isinstance(tool_call_id, str) or tool_call_id not in started_at:
        return
    latencies.append(_duration_ms(started_at.pop(tool_call_id), event.created_at))


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    rank = (len(values) - 1) * percentile
    lower = floor(rank)
    upper = ceil(rank)
    if lower == upper:
        return values[lower]
    weight = rank - lower
    return values[lower] + ((values[upper] - values[lower]) * weight)


def _duration_ms(started_at: datetime, finished_at: datetime) -> float:
    return max((finished_at - started_at).total_seconds() * 1_000, 0)


def _non_negative_int(value: Any) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _decimal(value: Any) -> Decimal:
    if value is None:
        return Decimal("0")
    try:
        parsed = Decimal(str(value))
    except (ValueError, TypeError):
        return Decimal("0")
    return max(parsed, Decimal("0"))
