from codeturn.domain.extensions import ToolManifest
from codeturn.runtime.tools.registry import ToolRuntime


class BuiltinToolProvider:
    name = "builtin"

    def __init__(self, runtime: ToolRuntime) -> None:
        self._runtime = runtime

    def manifests(self) -> tuple[ToolManifest, ...]:
        return tuple(
            ToolManifest(
                name=definition.name,
                description=definition.description,
                source="builtin",
                risk=definition.risk,
                decision=definition.decision,
                has_side_effects=definition.side_effects,
            )
            for definition in self._runtime.definitions
        )
