from dataclasses import replace

from repairpilot.domain.enums import PolicyDecision, ToolPermissionMode
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS
from repairpilot.runtime.tools.policy import ToolPolicy, ToolPolicyConfig


def definition(name: str):
    return next(item for item in DEFAULT_TOOL_DEFINITIONS if item.name == name)


def test_read_only_tool_is_allowed_and_write_needs_ask() -> None:
    policy = ToolPolicy()
    config = ToolPolicyConfig()
    assert policy.decide(definition("read_file"), config) is PolicyDecision.ALLOW
    assert policy.decide(definition("apply_patch"), config) is PolicyDecision.ASK


def test_trusted_auto_elevates_only_listed_tools() -> None:
    policy = ToolPolicy()
    config = ToolPolicyConfig(auto_enabled_tools=frozenset({"run_tests"}))
    assert policy.decide(definition("run_tests"), config) is PolicyDecision.ALLOW
    assert policy.decide(definition("apply_patch"), config) is PolicyDecision.ASK


def test_closed_tool_stays_denied() -> None:
    closed = replace(
        definition("read_file"),
        permission_mode=ToolPermissionMode.DENY,
    )
    assert (
        ToolPolicy().decide(closed, ToolPolicyConfig(auto_enabled_tools=frozenset({"read_file"})))
        is PolicyDecision.DENY
    )
