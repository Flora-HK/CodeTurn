import hashlib
import math
import os
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from codeturn.adapters.search.bm25 import BM25Config, BM25Hit, code_tokens
from codeturn.adapters.search.cache import (
    RepositoryIndexCache,
    RepositoryIndexDecision,
    RepositoryIndexRequirements,
)
from codeturn.adapters.search.chunker import RepositoryChunkConfig, RepositoryChunker
from codeturn.adapters.search.scanner import RepositoryScanner
from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.domain.enums import RepositoryIndexStatus
from codeturn.domain.extensions import (
    RepositoryChunk,
    RepositoryFileInfo,
    RepositoryIndexMetadata,
    RepositoryScanResult,
)
from codeturn.domain.workspace import WorkspaceRef


@dataclass(frozen=True, slots=True)
class RepositoryIndexBuildResult:
    metadata: RepositoryIndexMetadata
    decision: RepositoryIndexDecision
    file_count: int
    chunk_count: int
    duration_ms: int


class LocalRepositoryIndex:
    def __init__(
        self,
        *,
        index_root: Path,
        handles: WorkspaceHandleStore,
        scanner: RepositoryScanner | None = None,
        chunker: RepositoryChunker | None = None,
        bm25_config: BM25Config | None = None,
        requirements: RepositoryIndexRequirements | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._root = index_root.resolve()
        self._handles = handles
        self._scanner = scanner or RepositoryScanner(handles)
        self._chunker = chunker or RepositoryChunker(RepositoryChunkConfig())
        self._bm25_config = bm25_config or BM25Config()
        self._requirements = requirements or _default_requirements(self._bm25_config.version)
        self._cache = RepositoryIndexCache(self._root)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._locks: defaultdict[UUID, threading.Lock] = defaultdict(threading.Lock)
        self._locks_guard = threading.Lock()

    def database_path(self, workspace_id: UUID) -> Path:
        return self._cache.index_directory(workspace_id) / "index.sqlite3"

    def ensure(self, workspace: WorkspaceRef) -> RepositoryIndexBuildResult:
        started = time.monotonic()
        lock = self._workspace_lock(workspace.workspace_id)
        with lock:
            scan = self._scanner.scan(workspace)
            decision = self._cache.decide(
                workspace.workspace_id,
                manifest_sha256=scan.manifest_sha256,
                requirements=self._requirements,
            )
            database = self.database_path(workspace.workspace_id)
            if decision is RepositoryIndexDecision.REUSE and not _database_is_valid(database):
                decision = RepositoryIndexDecision.REBUILD
            chunks: tuple[RepositoryChunk, ...] | None = None
            if decision is RepositoryIndexDecision.INCREMENTAL:
                try:
                    chunks = self._incremental_update(workspace, scan, database)
                except (OSError, sqlite3.DatabaseError, ValueError):
                    decision = RepositoryIndexDecision.REBUILD
            if decision is RepositoryIndexDecision.REBUILD:
                chunks = self._full_rebuild(workspace, scan)
            metadata = self._metadata(workspace, scan)
            self._cache.write(workspace.workspace_id, metadata)
            if chunks is None:
                chunk_count = _chunk_count(database)
            else:
                chunk_count = len(chunks)
            return RepositoryIndexBuildResult(
                metadata=metadata,
                decision=decision,
                file_count=len(scan.files),
                chunk_count=chunk_count,
                duration_ms=max(0, round((time.monotonic() - started) * 1000)),
            )

    def search(
        self,
        workspace: WorkspaceRef,
        query: str,
        *,
        limit: int,
        paths: tuple[str, ...] = (),
        language: str | None = None,
        include_tests: bool = True,
    ) -> tuple[BM25Hit, ...]:
        database = self.database_path(workspace.workspace_id)
        if not _database_is_valid(database):
            self.ensure(workspace)
        try:
            return self._search_database(
                database,
                query,
                limit=limit,
                paths=paths,
                language=language,
                include_tests=include_tests,
            )
        except sqlite3.DatabaseError:
            self.ensure(workspace)
            return self._search_database(
                database,
                query,
                limit=limit,
                paths=paths,
                language=language,
                include_tests=include_tests,
            )

    def _full_rebuild(
        self,
        workspace: WorkspaceRef,
        scan: RepositoryScanResult,
    ) -> tuple[RepositoryChunk, ...]:
        directory = self._cache.index_directory(workspace.workspace_id)
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / f"index-{uuid4().hex}.sqlite3.tmp"
        try:
            connection = _open_database(temporary)
            try:
                _create_schema(connection)
                chunks = self._chunks_for_files(workspace, scan)
                with connection:
                    _insert_files(connection, scan)
                    _insert_chunks(connection, chunks)
                    _rebuild_statistics(connection)
            finally:
                connection.close()
            os.replace(temporary, self.database_path(workspace.workspace_id))
            return chunks
        finally:
            temporary.unlink(missing_ok=True)

    def _incremental_update(
        self,
        workspace: WorkspaceRef,
        scan: RepositoryScanResult,
        database: Path,
    ) -> tuple[RepositoryChunk, ...]:
        connection = _open_database(database)
        try:
            previous = {
                row[0]: row[1]
                for row in connection.execute("SELECT path, sha256 FROM files")
            }
            current = {item.path: item.sha256 for item in scan.files}
            changed_paths = sorted(
                path
                for path in current
                if path not in previous or previous[path] != current[path]
            )
            removed_paths = sorted(set(previous) - set(current))
            changed_files = tuple(item for item in scan.files if item.path in set(changed_paths))
            chunks = self._chunks_for_files(workspace, scan, files=changed_files)
            with connection:
                for path in (*changed_paths, *removed_paths):
                    connection.execute("DELETE FROM chunks WHERE path = ?", (path,))
                    connection.execute("DELETE FROM files WHERE path = ?", (path,))
                _insert_files(connection, scan)
                _insert_chunks(connection, chunks)
                _rebuild_statistics(connection)
            return chunks
        finally:
            connection.close()

    def _chunks_for_files(
        self,
        workspace: WorkspaceRef,
        scan: RepositoryScanResult,
        *,
        files: tuple[RepositoryFileInfo, ...] | None = None,
    ) -> tuple[RepositoryChunk, ...]:
        handle = self._handles.get(workspace.workspace_id)
        selected = scan.files if files is None else files
        chunks: list[RepositoryChunk] = []
        for item in selected:
            content = (handle.repo_root / item.path).read_text(encoding="utf-8")
            chunks.extend(self._chunker.chunk_file(item.path, item.language, content))
        return tuple(chunks)

    def _metadata(
        self,
        workspace: WorkspaceRef,
        scan: RepositoryScanResult,
    ) -> RepositoryIndexMetadata:
        index_id = hashlib.sha256(
            (
                f"{workspace.workspace_id}\0{workspace.base_commit}\0"
                f"{scan.manifest_sha256}\0{self._requirements.chunker_version}"
            ).encode()
        ).hexdigest()[:32]
        return RepositoryIndexMetadata(
            index_id=index_id,
            workspace_id=workspace.workspace_id,
            base_commit=workspace.base_commit,
            manifest_sha256=scan.manifest_sha256,
            chunker_version=self._requirements.chunker_version,
            index_format_version=self._requirements.index_format_version,
            bm25_config_version=self._requirements.bm25_config_version,
            embedding_models=self._requirements.embedding_models,
            embedding_dimensions=self._requirements.embedding_dimensions,
            reranker_model=self._requirements.reranker_model,
            created_at=self._clock(),
            status=RepositoryIndexStatus.READY,
        )

    def _search_database(
        self,
        database: Path,
        query: str,
        *,
        limit: int,
        paths: tuple[str, ...],
        language: str | None,
        include_tests: bool,
    ) -> tuple[BM25Hit, ...]:
        query_terms = Counter(code_tokens(query))
        if not query_terms:
            return ()
        connection = _open_database(database)
        try:
            placeholders = ",".join("?" for _ in query_terms)
            postings = connection.execute(
                f"SELECT term, chunk_id, field, tf FROM terms WHERE term IN ({placeholders})",
                tuple(query_terms),
            ).fetchall()
            if not postings:
                return ()
            candidate_ids = tuple({row[1] for row in postings})
            id_placeholders = ",".join("?" for _ in candidate_ids)
            rows = connection.execute(
                f"""
                SELECT chunk_id, path, language, start_line, end_line, symbol,
                       symbol_kind, content, content_sha256, chunk_sha256, is_test
                FROM chunks
                WHERE chunk_id IN ({id_placeholders})
                """,
                candidate_ids,
            ).fetchall()
            chunks = {
                row[0]: RepositoryChunk(
                    chunk_id=row[0],
                    path=row[1],
                    language=row[2],
                    start_line=row[3],
                    end_line=row[4],
                    symbol=row[5],
                    symbol_kind=row[6],
                    content=row[7],
                    content_sha256=row[8],
                    chunk_sha256=row[9],
                    is_test=bool(row[10]),
                )
                for row in rows
                if _matches_filters(
                    path=row[1],
                    language=row[2],
                    is_test=bool(row[10]),
                    paths=paths,
                    language_filter=language,
                    include_tests=include_tests,
                )
            }
            if not chunks:
                return ()
            allowed_ids = tuple(chunks)
            allowed_placeholders = ",".join("?" for _ in allowed_ids)
            term_rows = connection.execute(
                f"""
                SELECT term, chunk_id, field, tf FROM terms
                WHERE chunk_id IN ({allowed_placeholders}) AND term IN ({placeholders})
                """,
                (*allowed_ids, *query_terms),
            ).fetchall()
            lengths = {
                (row[0], row[1]): row[2]
                for row in connection.execute(
                    f"""
                    SELECT chunk_id, field, length FROM field_lengths
                    WHERE chunk_id IN ({allowed_placeholders})
                    """,
                    allowed_ids,
                )
            }
            averages = {
                row[0]: max(row[1], 1.0)
                for row in connection.execute("SELECT field, average_length FROM field_stats")
            }
            document_count = connection.execute(
                "SELECT COUNT(*) FROM chunks"
            ).fetchone()[0]
            frequencies_by_term = Counter(row[0] for row in term_rows)
            weights = {
                "symbol": self._bm25_config.symbol_weight,
                "path": self._bm25_config.path_weight,
                "code": self._bm25_config.code_weight,
                "doc": self._bm25_config.doc_weight,
            }
            field_tf: defaultdict[str, defaultdict[str, float]] = defaultdict(
                lambda: defaultdict(float)
            )
            for term, chunk_id, field, frequency in term_rows:
                length = lengths[(chunk_id, field)]
                average = averages.get(field, 1.0)
                normalized = frequency / (
                    1 - self._bm25_config.b + self._bm25_config.b * length / average
                )
                field_tf[chunk_id][term] += weights[field] * normalized
            scored: list[tuple[float, RepositoryChunk]] = []
            for chunk_id, by_term in field_tf.items():
                score = 0.0
                for term, weighted_tf in by_term.items():
                    frequency = frequencies_by_term[term]
                    inverse_frequency = math.log(
                        1 + (document_count - frequency + 0.5) / (frequency + 0.5)
                    )
                    score += (
                        query_terms[term]
                        * inverse_frequency
                        * weighted_tf
                        * (self._bm25_config.k1 + 1)
                        / (self._bm25_config.k1 + weighted_tf)
                    )
                scored.append((score, chunks[chunk_id]))
            scored.sort(key=lambda item: (-item[0], item[1].path, item[1].start_line))
            return tuple(
                BM25Hit(chunk=chunk, score=round(score, 9), rank=rank)
                for rank, (score, chunk) in enumerate(scored[:limit], start=1)
            )
        finally:
            connection.close()

    def _workspace_lock(self, workspace_id: UUID) -> threading.Lock:
        with self._locks_guard:
            return self._locks[workspace_id]


def _default_requirements(bm25_version: str) -> RepositoryIndexRequirements:
    return RepositoryIndexRequirements(
        chunker_version="chunker-v1",
        index_format_version="index-v1",
        bm25_config_version=bm25_version,
        embedding_models=(
            "jinaai/jina-embeddings-v2-base-code",
            "intfloat/multilingual-e5-large",
        ),
        embedding_dimensions=(768, 1024),
        reranker_model="BAAI/bge-reranker-base",
    )


def _open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        return connection
    except Exception:
        connection.close()
        raise


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE files (
            path TEXT PRIMARY KEY,
            language TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            is_test INTEGER NOT NULL
        );
        CREATE TABLE chunks (
            chunk_id TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            language TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            symbol TEXT,
            symbol_kind TEXT NOT NULL,
            content TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            chunk_sha256 TEXT NOT NULL,
            is_test INTEGER NOT NULL
        );
        CREATE INDEX chunks_path ON chunks(path);
        CREATE TABLE terms (
            term TEXT NOT NULL,
            chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE,
            field TEXT NOT NULL,
            tf INTEGER NOT NULL,
            PRIMARY KEY(term, chunk_id, field)
        );
        CREATE INDEX terms_chunk ON terms(chunk_id);
        CREATE TABLE field_lengths (
            chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE,
            field TEXT NOT NULL,
            length INTEGER NOT NULL,
            PRIMARY KEY(chunk_id, field)
        );
        CREATE TABLE field_stats (
            field TEXT PRIMARY KEY,
            average_length REAL NOT NULL
        );
        """
    )


def _insert_files(connection: sqlite3.Connection, scan: RepositoryScanResult) -> None:
    connection.executemany(
        """
        INSERT OR REPLACE INTO files(path, language, size_bytes, sha256, is_test)
        VALUES(?, ?, ?, ?, ?)
        """,
        (
            (item.path, item.language, item.size_bytes, item.sha256, int(item.is_test))
            for item in scan.files
        ),
    )


def _insert_chunks(
    connection: sqlite3.Connection,
    chunks: tuple[RepositoryChunk, ...],
) -> None:
    for chunk in chunks:
        connection.execute(
            """
            INSERT INTO chunks(
                chunk_id, path, language, start_line, end_line, symbol,
                symbol_kind, content, content_sha256, chunk_sha256, is_test
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chunk.chunk_id,
                chunk.path,
                chunk.language,
                chunk.start_line,
                chunk.end_line,
                chunk.symbol,
                chunk.symbol_kind,
                chunk.content,
                chunk.content_sha256,
                chunk.chunk_sha256,
                int(chunk.is_test),
            ),
        )
        fields = _field_tokens(chunk)
        for field, tokens in fields.items():
            counts = Counter(tokens)
            connection.executemany(
                "INSERT INTO terms(term, chunk_id, field, tf) VALUES(?, ?, ?, ?)",
                ((term, chunk.chunk_id, field, count) for term, count in counts.items()),
            )
            connection.execute(
                "INSERT INTO field_lengths(chunk_id, field, length) VALUES(?, ?, ?)",
                (chunk.chunk_id, field, len(tokens)),
            )


def _rebuild_statistics(connection: sqlite3.Connection) -> None:
    connection.execute("DELETE FROM field_stats")
    connection.execute(
        """
        INSERT INTO field_stats(field, average_length)
        SELECT field, MAX(AVG(length), 1.0) FROM field_lengths GROUP BY field
        """
    )


def _field_tokens(chunk: RepositoryChunk) -> dict[str, list[str]]:
    doc_parts = __import__("re").findall(
        r"#[^\n]*|(?:'''|\"\"\")[\s\S]*?(?:'''|\"\"\")",
        chunk.content,
    )
    return {
        "symbol": code_tokens(chunk.symbol or ""),
        "path": code_tokens(chunk.path),
        "code": code_tokens(chunk.content),
        "doc": code_tokens("\n".join(doc_parts)),
    }


def _database_is_valid(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        connection = _open_database(path)
        try:
            result = connection.execute("PRAGMA quick_check").fetchone()
            return result == ("ok",) and connection.execute(
                "SELECT COUNT(*) FROM chunks"
            ).fetchone() is not None
        finally:
            connection.close()
    except sqlite3.DatabaseError:
        return False


def _chunk_count(path: Path) -> int:
    connection = _open_database(path)
    try:
        return int(connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
    finally:
        connection.close()


def _matches_filters(
    *,
    path: str,
    language: str,
    is_test: bool,
    paths: tuple[str, ...],
    language_filter: str | None,
    include_tests: bool,
) -> bool:
    if not include_tests and is_test:
        return False
    if language_filter is not None and language != language_filter:
        return False
    return not paths or any(
        path == value or path.startswith(f"{value.rstrip('/')}/")
        for value in paths
    )
