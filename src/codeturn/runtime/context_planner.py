from dataclasses import dataclass

from codeturn.domain.context_plan import (
    ContextOmission,
    ContextOmissionReason,
    ContextPlan,
    ContextSelection,
    ContextSelectionReason,
)


@dataclass(frozen=True, slots=True)
class ContextUnit:
    sequence: int
    priority: int
    token_cost: int
    message_count: int = 1
    required: bool = False


class ContextPlanner:
    def plan(
        self,
        units: tuple[ContextUnit, ...],
        *,
        base_tokens: int,
        token_budget: int,
        base_messages: int = 0,
        max_messages: int | None = None,
    ) -> ContextPlan:
        required_tokens = sum(unit.token_cost for unit in units if unit.required)
        if base_tokens + required_tokens > token_budget:
            raise ValueError("required context exceeds budget")
        required_messages = sum(unit.message_count for unit in units if unit.required)
        if (
            max_messages is not None
            and base_messages + required_messages > max_messages
        ):
            raise ValueError("required context exceeds message limit")

        used_tokens = base_tokens
        used_messages = base_messages
        selected: list[ContextSelection] = []
        omitted: list[ContextOmission] = []
        required = sorted(
            (unit for unit in units if unit.required),
            key=lambda unit: unit.sequence,
        )
        optional = sorted(
            (unit for unit in units if not unit.required),
            key=lambda unit: (-unit.priority, unit.sequence),
        )
        for unit in (*required, *optional):
            exceeds_tokens = used_tokens + unit.token_cost > token_budget
            exceeds_messages = (
                max_messages is not None
                and used_messages + unit.message_count > max_messages
            )
            if exceeds_tokens or exceeds_messages:
                omitted.append(
                    ContextOmission(
                        sequence=unit.sequence,
                        reason=(
                            ContextOmissionReason.MESSAGE_LIMIT
                            if exceeds_messages
                            else ContextOmissionReason.BUDGET
                        ),
                    )
                )
                continue
            used_tokens += unit.token_cost
            used_messages += unit.message_count
            selected.append(
                ContextSelection(
                    sequence=unit.sequence,
                    reason=(
                        ContextSelectionReason.PROTECTED
                        if unit.required
                        else ContextSelectionReason.RELEVANCE
                    ),
                )
            )

        return ContextPlan(
            selected=tuple(sorted(selected, key=lambda item: item.sequence)),
            omitted=tuple(omitted),
            estimated_tokens=used_tokens,
            token_budget=token_budget,
        )
