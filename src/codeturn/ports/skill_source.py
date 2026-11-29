from typing import Protocol, runtime_checkable

from codeturn.domain.extensions import SkillContext


@runtime_checkable
class SkillSource(Protocol):
    async def load(self, skill_id: str, version: str) -> SkillContext: ...
