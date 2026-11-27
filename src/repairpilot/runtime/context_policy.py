import json
from dataclasses import dataclass
from math import ceil

from repairpilot.domain.run import AgentRun
from repairpilot.runtime.context_models import ContextToolRecord
from repairpilot.runtime.token_estimator import TokenEstimator


@dataclass(frozen=True, slots=True)
class ContextCompactionConfig:
    trigger_ratio: float = 0.8
    observation_ratio: float = 0.4
    keep_recent_records: int = 6
    min_compactible_records: int = 2
    duplicate_streak_limit: int = 3
    max_summary_chars: int = 8_000

    def __post_init__(self) -> None:
        if not 0 < self.trigger_ratio <= 1:
            raise ValueError("trigger_ratio must be in (0, 1]")
        if not 0 < self.observation_ratio <= 1:
            raise ValueError("observation_ratio must be in (0, 1]")
        if self.keep_recent_records < 1:
            raise ValueError("keep_recent_records must be positive")
        if self.min_compactible_records < 1:
            raise ValueError("min_compactible_records must be positive")
        if self.duplicate_streak_limit < 2:
            raise ValueError("duplicate_streak_limit must be at least two")
        if self.max_summary_chars < 1:
            raise ValueError("max_summary_chars must be positive")


@dataclass(frozen=True, slots=True)
class CompactionDecision:
    should_compact: bool
    reason: str | None
    compactible_record_count: int


class ContextCompactionPolicy:
    def __init__(
        self,
        config: ContextCompactionConfig = ContextCompactionConfig(),
    ) -> None:
        self.config = config
        self._estimator = TokenEstimator()

    def decide(
        self,
        run: AgentRun,
        records: tuple[ContextToolRecord, ...],
        *,
        estimated_input_tokens: int,
        remaining_input_tokens: int,
    ) -> CompactionDecision:
        _ = run
        compactible = max(len(records) - self.config.keep_recent_records, 0)
        if compactible < self.config.min_compactible_records:
            return CompactionDecision(False, None, compactible)
        if remaining_input_tokens <= 0:
            return CompactionDecision(False, None, compactible)

        if estimated_input_tokens >= ceil(remaining_input_tokens * self.config.trigger_ratio):
            return CompactionDecision(True, "input_budget", compactible)

        observation_tokens = sum(self._estimate_record(record) for record in records)
        if observation_tokens >= ceil(remaining_input_tokens * self.config.observation_ratio):
            return CompactionDecision(True, "observation_budget", compactible)

        if self._has_duplicate_streak(records):
            return CompactionDecision(True, "duplicate_logs", compactible)

        if compactible >= self.config.min_compactible_records:
            return CompactionDecision(True, "record_limit", compactible)
        return CompactionDecision(False, None, compactible)

    def _estimate_record(self, record: ContextToolRecord) -> int:
        text = json.dumps(
            {
                "tool_name": record.tool_name,
                "arguments_digest": record.arguments_digest,
                "observation": record.observation.model_dump(mode="json"),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return self._estimator.estimate_text(text)

    def _has_duplicate_streak(self, records: tuple[ContextToolRecord, ...]) -> bool:
        count = self.config.duplicate_streak_limit
        if len(records) < count:
            return False
        signatures = tuple(
            (
                record.observation.status.value,
                record.observation.summary,
                json.dumps(
                    record.observation.structured_data,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            for record in records[-count:]
        )
        return len(set(signatures)) == 1
