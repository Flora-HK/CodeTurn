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
    required: bool = False


class ContextPlanner:
    def plan(
        self,
        units: tuple[ContextUnit, ...],
        *,
        base_tokens: int,
        token_budget: int,
    ) -> ContextPlan:
        required_tokens = sum(unit.token_cost for unit in units if unit.required)
        if base_tokens + required_tokens > token_budget:
            raise ValueError("required context exceeds budget")

        used_tokens = base_tokens
        selected: list[ContextSelection] = []
        omitted: list[ContextOmission] = []
        ranked = sorted(units, key=lambda unit: (-unit.priority, unit.sequence))
        for unit in ranked:
            if used_tokens + unit.token_cost > token_budget:
                omitted.append(
                    ContextOmission(
                        sequence=unit.sequence,
                        reason=ContextOmissionReason.BUDGET,
                    )
                )
                continue
            used_tokens += unit.token_cost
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
