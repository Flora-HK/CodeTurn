from repairpilot.domain.enums import ToolPermissionMode, ToolRiskLevel
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS


def test_default_catalog_contains_six_tools() -> None:
    definitions = {item.name: item for item in DEFAULT_TOOL_DEFINITIONS}
    assert set(definitions) == {
        "list_files",
        "search_code",
        "read_file",
        "apply_patch",
        "run_tests",
        "git_diff",
    }
    assert definitions["list_files"].permission_mode is ToolPermissionMode.READ_ONLY
    assert definitions["apply_patch"].permission_mode is ToolPermissionMode.ASK
    assert definitions["run_tests"].risk_level is ToolRiskLevel.PROCESS


def test_catalog_has_distinct_schema_models() -> None:
    assert all(item.arguments_model is not item.result_model for item in DEFAULT_TOOL_DEFINITIONS)
