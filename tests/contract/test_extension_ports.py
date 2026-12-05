from uuid import UUID

from codeturn.adapters.tools.builtin_provider import BuiltinToolProvider
from codeturn.domain.extensions import RepositorySearchEvidence, SkillContext
from codeturn.ports.repository_search import RepositorySearch
from codeturn.ports.skill_source import SkillSource
from codeturn.runtime.tools.registry import ToolRuntime


class FakeSearch:
    async def search(self, workspace, query, *, limit):
        _ = workspace, query, limit
        return RepositorySearchEvidence(query="query", hits=())


class FakeSkills:
    async def load(self, skill_id: str, version: str) -> SkillContext:
        return SkillContext(
            skill_id=skill_id,
            version=version,
            instructions=("Inspect before changing code.",),
            resource_artifact_ids=(UUID(int=1),),
        )


def test_extension_ports_are_context_only_and_bounded() -> None:
    assert isinstance(FakeSearch(), RepositorySearch)
    assert isinstance(FakeSkills(), SkillSource)
    skill = __import__("asyncio").run(FakeSkills().load("code-review", "1.0"))
    assert skill.instructions == ("Inspect before changing code.",)


def test_builtin_provider_uses_runtime_manifests() -> None:
    runtime = ToolRuntime(handlers={})
    provider = BuiltinToolProvider(runtime)
    manifests = provider.manifests()
    assert {item.name for item in manifests} >= {
        "read_file",
        "search_repository",
        "apply_patch",
        "run_tests",
    }
    assert all(item.source == "builtin" for item in manifests)
