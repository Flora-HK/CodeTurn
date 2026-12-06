import asyncio
from uuid import UUID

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
        index_build_timeout_seconds: float = 600.0,
    ) -> None:
        self._handles = handles
        self._index = index
        self._artifacts = artifacts
        self._index_build_timeout_seconds = index_build_timeout_seconds
        self._index_artifacts: dict[tuple[UUID, str], UUID] = {}
        self._map_artifacts: dict[tuple[UUID, str], UUID] = {}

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
        await self._index.prepare_embeddings(
            scope.workspace_ref,
            timeout_seconds=self._index_build_timeout_seconds,
        )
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
            metadata = await asyncio.to_thread(
                self._index.index_metadata,
                scope.workspace_ref,
            )
            index_key = (scope.session_id, metadata.index_id)
            index_artifact_id = self._index_artifacts.get(index_key)
            if index_artifact_id is None:
                index_reference = await self._artifacts.put(
                    session_id=scope.session_id,
                    turn_id=scope.turn_id,
                    kind=ArtifactKind.REPOSITORY_INDEX,
                    media_type="application/vnd.codeturn.repository-index+json",
                    content=metadata.model_dump_json(exclude_none=True).encode(),
                )
                index_artifact_id = index_reference.artifact_id
                self._index_artifacts[index_key] = index_artifact_id
            repository_map = await asyncio.to_thread(
                self._index.repository_map,
                scope.workspace_ref,
            )
            map_key = (scope.session_id, repository_map.index_id)
            map_artifact_id = self._map_artifacts.get(map_key)
            if map_artifact_id is None:
                map_reference = await self._artifacts.put(
                    session_id=scope.session_id,
                    turn_id=scope.turn_id,
                    kind=ArtifactKind.REPOSITORY_MAP,
                    media_type="application/vnd.codeturn.repository-map+json",
                    content=repository_map.model_dump_json(exclude_none=True).encode(),
                )
                map_artifact_id = map_reference.artifact_id
                self._map_artifacts[map_key] = map_artifact_id
            reference = await self._artifacts.put(
                session_id=scope.session_id,
                turn_id=scope.turn_id,
                kind=ArtifactKind.SEARCH_EVIDENCE,
                media_type="application/vnd.codeturn.search-evidence+json",
                content=evidence.model_dump_json(exclude_none=True).encode(),
            )
            artifact_ids = (
                index_artifact_id,
                map_artifact_id,
                reference.artifact_id,
            )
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
            index_file_count=evidence.index_file_count,
            index_chunk_count=evidence.index_chunk_count,
            index_decision=evidence.index_decision,
            invalid_reference_count=evidence.invalid_reference_count,
            no_result=evidence.no_result,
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
