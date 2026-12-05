from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.base import DomainModel
from codeturn.domain.enums import ArtifactKind
from codeturn.domain.errors import WorkspaceEscape
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.runtime.tools.schemas import (
    SearchRepositoryArguments,
    SearchRepositoryResult,
)


class WorkspaceRepositorySearchHandler:
    def __init__(
        self,
        *,
        handles: WorkspaceHandleStore,
        index: LocalRepositoryIndex,
        artifacts: ArtifactStore | None = None,
    ) -> None:
        self._handles = handles
        self._index = index
        self._artifacts = artifacts

    async def search_repository(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> SearchRepositoryResult:
        if (
            not isinstance(arguments, SearchRepositoryArguments)
            or scope.workspace_ref is None
        ):
            raise WorkspaceEscape("workspace is unavailable")
        handle = self._handles.get(scope.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, scope.allowed_paths)
        search_paths = _validated_paths(guard, arguments.paths)
        if not search_paths and scope.allowed_paths:
            search_paths = _validated_paths(guard, scope.allowed_paths)
        evidence = await self._index.search_repository(
            scope.workspace_ref,
            arguments.query,
            limit=arguments.limit,
            paths=search_paths,
            language=arguments.language,
            include_tests=arguments.include_tests,
        )
        artifact_ids = ()
        if self._artifacts is not None:
            reference = await self._artifacts.put(
                session_id=scope.session_id,
                turn_id=scope.turn_id,
                kind=ArtifactKind.SEARCH_EVIDENCE,
                media_type="application/vnd.codeturn.search-evidence+json",
                content=evidence.model_dump_json(exclude_none=True).encode(),
            )
            artifact_ids = (reference.artifact_id,)
            evidence = evidence.model_copy(
                update={
                    "artifact_id": reference.artifact_id,
                    "hits": tuple(
                        hit.model_copy(update={"artifact_id": reference.artifact_id})
                        for hit in evidence.hits
                    ),
                }
            )
        return SearchRepositoryResult(
            summary=(
                f"found {len(evidence.hits)} repository chunks via "
                f"{evidence.strategy}"
            ),
            query=evidence.query,
            strategy=evidence.strategy,
            index_id=evidence.index_id,
            degraded=evidence.degraded,
            missing_channels=evidence.missing_channels,
            candidate_counts=evidence.candidate_counts,
            hits=evidence.hits,
            truncated=evidence.truncated,
            duration_ms=evidence.duration_ms,
            artifact_ids=artifact_ids,
        )


def _validated_paths(
    guard: WorkspacePathGuard,
    paths: tuple[str, ...],
) -> tuple[str, ...]:
    normalized: list[str] = []
    for value in paths:
        try:
            resolved = guard.resolve_directory(value)
        except WorkspaceEscape:
            resolved = guard.resolve_file(value)
        relative = guard.relative(resolved)
        if relative != "." and relative not in normalized:
            normalized.append(relative)
    return tuple(normalized)
