from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.tools.repository import WorkspaceRepositorySearchHandler
from codeturn.adapters.tools.tests import WorkspaceTestHandlers
from codeturn.runtime.tools.registry import ToolHandler


def build_workspace_tool_handlers(
    *,
    files: WorkspaceFileHandlers,
    git: WorkspaceGitHandlers,
    tests: WorkspaceTestHandlers | None = None,
    repository: WorkspaceRepositorySearchHandler | None = None,
) -> dict[str, ToolHandler]:
    handlers: dict[str, ToolHandler] = {
        "list_files": files.list_files,
        "glob": files.glob,
        "repository_overview": files.repository_overview,
        "search_code": files.search_code,
        "read_file": files.read_file,
        "git_diff": git.git_diff,
        "apply_patch": git.apply_patch,
    }
    if tests is not None:
        handlers["run_tests"] = tests.run_tests
    if repository is not None:
        handlers["search_repository"] = repository.search_repository
    return handlers
