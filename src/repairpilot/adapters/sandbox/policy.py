import re

from repairpilot.domain.errors import ToolDenied
from repairpilot.domain.run import AgentRun

DEFAULT_TEST_PREFIXES = frozenset(
    {
        ("pytest",),
        ("python", "-m", "pytest"),
    }
)
_NODE_ID_PART = re.compile(r"^[A-Za-z0-9_.\-\[\]]+$")


class TestCommandPolicy:
    __test__ = False

    def __init__(
        self,
        prefixes: frozenset[tuple[str, ...]] = DEFAULT_TEST_PREFIXES,
    ) -> None:
        self._prefixes = prefixes

    def resolve(
        self,
        run: AgentRun,
        targets: tuple[str, ...],
    ) -> tuple[str, ...]:
        command = run.spec.test_command
        if not any(command[: len(prefix)] == prefix for prefix in self._prefixes):
            raise ToolDenied("test command is not allowed")
        if targets == command:
            targets = ()
        validated = tuple(self._validate_target(target) for target in targets)
        return (*command, *validated)

    def _validate_target(self, target: str) -> str:
        if (
            not target
            or target != target.strip()
            or any(character.isspace() for character in target)
            or target.startswith("-")
            or "\x00" in target
            or "\\" in target
            or target.startswith("/")
        ):
            raise ToolDenied("test target is not allowed")
        path, *node_parts = target.split("::")
        if (
            not path
            or path.startswith("/")
            or ":" in path
            or any(part in {"", ".", ".."} for part in path.split("/"))
        ):
            raise ToolDenied("test target is not allowed")
        if any(not _NODE_ID_PART.fullmatch(part) for part in node_parts):
            raise ToolDenied("test target is not allowed")
        return target
