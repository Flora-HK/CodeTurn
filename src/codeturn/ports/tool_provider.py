from typing import Protocol, runtime_checkable

from codeturn.domain.extensions import ToolManifest


@runtime_checkable
class ToolProvider(Protocol):
    @property
    def name(self) -> str: ...

    def manifests(self) -> tuple[ToolManifest, ...]: ...
