from dataclasses import dataclass

from repairpilot.domain.enums import PolicyDecision, ToolPermissionMode
from repairpilot.runtime.tools.catalog import ToolDefinition


@dataclass(frozen=True, slots=True)
class ToolPolicyConfig:
    auto_enabled_tools: frozenset[str] = frozenset()


class ToolPolicy:
    def decide(
        self,
        definition: ToolDefinition,
        config: ToolPolicyConfig,
    ) -> PolicyDecision:
        mode = definition.permission_mode
        if mode is ToolPermissionMode.DENY:
            return PolicyDecision.DENY
        if mode is ToolPermissionMode.READ_ONLY:
            return PolicyDecision.ALLOW
        if mode is ToolPermissionMode.AUTO:
            return PolicyDecision.ALLOW
        if mode is ToolPermissionMode.ASK:
            if definition.name in config.auto_enabled_tools:
                return PolicyDecision.ALLOW
            return PolicyDecision.ASK
        return PolicyDecision.DENY
