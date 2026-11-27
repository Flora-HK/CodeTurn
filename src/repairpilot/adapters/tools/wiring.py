from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.runtime.tools.registry import ToolHandler


def build_real_tool_handlers(
    *,
    read_tools: WorkspaceReadHandlers,
    git_tools: WorkspaceGitHandlers,
    test_tools: WorkspaceTestHandlers,
) -> dict[str, ToolHandler]:
    return {
        "list_files": read_tools.list_files,
        "search_code": read_tools.search_code,
        "read_file": read_tools.read_file,
        "apply_patch": git_tools.apply_patch,
        "run_tests": test_tools.run_tests,
        "git_diff": git_tools.git_diff,
    }
