from pathlib import Path
from typing import Protocol, runtime_checkable


class RepositoryPickerUnavailable(RuntimeError):
    pass


@runtime_checkable
class RepositoryPicker(Protocol):
    async def pick(self, initial_directory: Path) -> str | None: ...
