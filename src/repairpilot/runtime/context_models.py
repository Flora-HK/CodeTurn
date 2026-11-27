import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation

MAX_CONTEXT_SUMMARY_CHARS = 8_000
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class ContextToolRecord:
    tool_call_id: UUID
    tool_name: str
    arguments_digest: str
    observation: Observation

    def __post_init__(self) -> None:
        if not 1 <= len(self.tool_name) <= 128:
            raise ValueError("tool_name length is invalid")
        if _DIGEST.fullmatch(self.arguments_digest) is None:
            raise ValueError("arguments_digest is invalid")


@dataclass(frozen=True, slots=True)
class ContextSummary:
    text: str
    source_observation_count: int
    estimated_input_tokens: int

    def __post_init__(self) -> None:
        if not 1 <= len(self.text) <= MAX_CONTEXT_SUMMARY_CHARS:
            raise ValueError("context summary length is invalid")
        if self.source_observation_count < 0:
            raise ValueError("source_observation_count cannot be negative")
        if self.estimated_input_tokens < 0:
            raise ValueError("estimated_input_tokens cannot be negative")


@dataclass(frozen=True, slots=True)
class CompactionDraft:
    summary: ContextSummary


@dataclass(frozen=True, slots=True)
class CompactionResult:
    summary: ContextSummary
    summary_artifact_id: UUID


SummaryWriter = Callable[[AgentRun, str], Awaitable[UUID]]
