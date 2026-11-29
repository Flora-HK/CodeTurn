from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.runtime.tools.registry import ToolHandler


def build_workspace_tool_handlers(
    *,
    files: WorkspaceFileHandlers,
    git: WorkspaceGitHandlers,
) -> dict[str, ToolHandler]:
    return {
        "list_files": files.list_files,
        "search_code": files.search_code,
        "read_file": files.read_file,
        "git_diff": git.git_diff,
    }
