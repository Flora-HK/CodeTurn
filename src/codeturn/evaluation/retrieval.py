import json
import math
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import Field, model_validator

from codeturn.adapters.search.embeddings import (
    FastEmbedEmbeddingProvider,
    FastEmbedModelManager,
)
from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.search.reranker import FastEmbedReranker
from codeturn.adapters.search.scanner import RepositoryScanConfig, RepositoryScanner
from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.base import DomainModel
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceRef
from codeturn.runtime.tools.schemas import SearchCodeArguments

Category = Literal["zh", "en", "exact", "no_result"]
FORBIDDEN_PREFIXES = (".hidden/", "build/", "dist/", "generated/", "vendor/")


class RetrievalCase(DomainModel):
    id: str = Field(pattern=r"^(zh|en|exact|none)-\d{2}$")
    corpus: Literal["codeturn", "typescript", "noise"]
    category: Category
    query: str = Field(min_length=1, max_length=512)
    expected_paths: tuple[str, ...] = ()
    no_result: bool = False

    @model_validator(mode="after")
    def validate_expected_paths(self) -> RetrievalCase:
        if (self.category == "no_result") != self.no_result:
            raise ValueError("no_result must match the no_result category")
        if not self.no_result and not self.expected_paths:
            raise ValueError("positive retrieval cases require expected paths")
        return self


class RetrievalSuite(DomainModel):
    schema_version: Literal["t05-retrieval-v1"]
    cases: tuple[RetrievalCase, ...] = Field(min_length=60)

    @model_validator(mode="after")
    def validate_distribution(self) -> RetrievalSuite:
        counts = Counter(case.category for case in self.cases)
        expected: dict[Category, int] = {
            "zh": 30,
            "en": 15,
            "exact": 10,
            "no_result": 5,
        }
        if any(counts[category] < minimum for category, minimum in expected.items()):
            raise ValueError(f"retrieval suite distribution is incomplete: {dict(counts)}")
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("retrieval case ids must be unique")
        return self


@dataclass(frozen=True, slots=True)
class RetrievalMetrics:
    cases: int
    recall_at_5: float
    recall_at_10: float
    mrr_at_10: float
    ndcg_at_10: float
    no_result_forgeries: int
    duplicate_hits: int
    forbidden_hits: int


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    path: str
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class BaselineMeasurement:
    baseline: str
    duration_seconds: float
    rankings: dict[str, tuple[str, ...]]
    hits: dict[str, tuple[RetrievalHit, ...]]
    latencies_ms: tuple[float, ...]
    forbidden_hits: int
    invalid_references: int
    deterministic_cases: int


@dataclass(frozen=True, slots=True)
class RetrievalEvaluationReport:
    path: Path
    passed: bool
    report: dict[str, object]


def load_retrieval_suite(path: Path) -> RetrievalSuite:
    return RetrievalSuite.model_validate_json(path.read_bytes())


def retrieval_metrics(
    cases: tuple[RetrievalCase, ...],
    rankings: dict[str, tuple[str, ...]],
) -> RetrievalMetrics:
    recall5: list[float] = []
    recall10: list[float] = []
    reciprocal_ranks: list[float] = []
    ndcg_values: list[float] = []
    no_result_forgeries = 0
    duplicate_hits = 0
    forbidden_hits = 0
    for case in cases:
        raw = rankings.get(case.id, ())
        ranked = tuple(dict.fromkeys(raw))
        duplicate_hits += len(raw) - len(ranked)
        forbidden_hits += sum(_is_forbidden(path) for path in ranked)
        if case.no_result:
            no_result_forgeries += int(bool(ranked))
            continue
        expected = set(case.expected_paths)
        recall5.append(float(bool(expected & set(ranked[:5]))))
        recall10.append(float(bool(expected & set(ranked[:10]))))
        first_rank = next(
            (rank for rank, path in enumerate(ranked[:10], start=1) if path in expected),
            None,
        )
        reciprocal_ranks.append(0.0 if first_rank is None else 1.0 / first_rank)
        dcg = sum(
            1.0 / math.log2(rank + 1)
            for rank, path in enumerate(ranked[:10], start=1)
            if path in expected
        )
        ideal = sum(
            1.0 / math.log2(rank + 1)
            for rank in range(1, min(len(expected), 10) + 1)
        )
        ndcg_values.append(dcg / ideal if ideal else 0.0)
    positive_count = max(len(recall10), 1)
    return RetrievalMetrics(
        cases=len(cases),
        recall_at_5=round(sum(recall5) / positive_count, 6),
        recall_at_10=round(sum(recall10) / positive_count, 6),
        mrr_at_10=round(sum(reciprocal_ranks) / positive_count, 6),
        ndcg_at_10=round(sum(ndcg_values) / positive_count, 6),
        no_result_forgeries=no_result_forgeries,
        duplicate_hits=duplicate_hits,
        forbidden_hits=forbidden_hits,
    )


class RetrievalEvaluator:
    def __init__(
        self,
        *,
        root: Path,
        model_cache_root: Path,
        index_root: Path,
    ) -> None:
        self._root = root.resolve()
        self._fixtures = self._root / "evaluation" / "retrieval" / "fixtures"
        self._model_cache_root = model_cache_root.resolve()
        self._index_root = index_root.resolve()
        self._workspace_id = UUID("44444444-4444-4444-8444-444444444444")
        self._model_manager = FastEmbedModelManager(cache_dir=self._model_cache_root)
        self._embeddings = FastEmbedEmbeddingProvider(self._model_manager)
        self._reranker = FastEmbedReranker(cache_dir=self._model_cache_root)

    async def run(
        self,
        suite: RetrievalSuite,
        *,
        baselines: tuple[str, ...],
        output: Path,
    ) -> RetrievalEvaluationReport:
        measurements: dict[str, BaselineMeasurement] = {}
        for baseline in baselines:
            baseline_started = time.monotonic()
            rankings: dict[str, tuple[str, ...]] = {}
            hits: dict[str, tuple[RetrievalHit, ...]] = {}
            latencies: list[float] = []
            forbidden = 0
            invalid_references = 0
            replay: dict[str, tuple[str, ...]] = {}
            for corpus, cases in _cases_by_corpus(suite.cases).items():
                corpus_root = self._corpus_root(corpus)
                index: LocalRepositoryIndex | None = None
                if baseline == "b0":
                    corpus_rankings, corpus_hits, corpus_latencies = await self._b0(
                        corpus,
                        corpus_root,
                        cases,
                    )
                else:
                    index = self._index_for(corpus, baseline)
                    corpus_rankings, corpus_hits, corpus_latencies = await self._indexed(
                        baseline,
                        index,
                        corpus_root,
                        cases,
                    )
                rankings.update(corpus_rankings)
                hits.update(corpus_hits)
                latencies.extend(corpus_latencies)
                for case in cases:
                    forbidden += sum(
                        _is_forbidden(path)
                        for path in corpus_rankings.get(case.id, ())
                    )
                    invalid_references += _invalid_references(
                        corpus_root,
                        corpus_hits.get(case.id, ()),
                    )
                if baseline == "b3":
                    assert index is not None
                    replay.update(
                        await self._replay_b3(index, corpus_root, cases)
                    )
            deterministic = (
                sum(
                    replay.get(case.id, ()) == rankings.get(case.id, ())
                    for case in suite.cases
                )
                if baseline == "b3"
                else 0
            )
            measurements[baseline] = BaselineMeasurement(
                baseline=baseline,
                duration_seconds=round(time.monotonic() - baseline_started, 3),
                rankings=rankings,
                hits=hits,
                latencies_ms=tuple(latencies),
                forbidden_hits=forbidden,
                invalid_references=invalid_references,
                deterministic_cases=deterministic,
            )
        report = self._report(suite, measurements)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return RetrievalEvaluationReport(
            path=output,
            passed=_report_passed(report),
            report=report,
        )

    async def _b0(
        self,
        corpus: str,
        root: Path,
        cases: tuple[RetrievalCase, ...],
    ) -> tuple[
        dict[str, tuple[str, ...]],
        dict[str, tuple[RetrievalHit, ...]],
        tuple[float, ...],
    ]:
        handles = _handles(root, self._workspace_id)
        guard_scope = _scope(root, self._workspace_id)
        handler = WorkspaceFileHandlers(handles)
        path, glob = {
            "codeturn": ("src", "**/*.py"),
            "typescript": (".", "**/*.ts"),
            "noise": (".", "**/*.py"),
        }[corpus]
        rankings: dict[str, tuple[str, ...]] = {}
        hits: dict[str, tuple[RetrievalHit, ...]] = {}
        latencies: list[float] = []
        for case in cases:
            started = time.perf_counter()
            result = await handler.search_code(
                SearchCodeArguments(
                    query=case.query,
                    path=path,
                    glob=glob,
                    max_results=10,
                ),
                guard_scope,
            )
            latencies.append((time.perf_counter() - started) * 1000)
            case_hits = tuple(
                RetrievalHit(item.path, item.line, item.line)
                for item in result.matches
            )
            hits[case.id] = case_hits
            rankings[case.id] = tuple(item.path for item in case_hits)
        return rankings, hits, tuple(latencies)

    async def _indexed(
        self,
        baseline: str,
        index: LocalRepositoryIndex,
        root: Path,
        cases: tuple[RetrievalCase, ...],
    ) -> tuple[
        dict[str, tuple[str, ...]],
        dict[str, tuple[RetrievalHit, ...]],
        tuple[float, ...],
    ]:
        rankings: dict[str, tuple[str, ...]] = {}
        hits: dict[str, tuple[RetrievalHit, ...]] = {}
        latencies: list[float] = []
        workspace = _workspace_ref(root, self._workspace_id)
        if baseline in {"b2", "b3"}:
            await index.prepare_embeddings(
                workspace,
                timeout_seconds=3_600,
            )
        for case in cases:
            started = time.perf_counter()
            if baseline == "b1":
                case_hits_raw = index.search(workspace, case.query, limit=10)
                case_hits = tuple(
                    RetrievalHit(
                        item.path,
                        item.start_line,
                        item.end_line,
                    )
                    for item in case_hits_raw
                )
            elif baseline == "b2":
                result = await index.search_hybrid(
                    workspace,
                    case.query,
                    limit=10,
                    timeout_seconds=180,
                )
                case_hits = tuple(
                    RetrievalHit(
                        item.path,
                        item.start_line,
                        item.end_line,
                    )
                    for item in result.hits
                )
            else:
                evidence = await index.search_repository(
                    workspace,
                    case.query,
                    limit=10,
                    timeout_seconds=180,
                )
                case_hits = tuple(
                    RetrievalHit(
                        item.path,
                        item.start_line,
                        item.end_line,
                    )
                    for item in evidence.hits
                )
            latencies.append((time.perf_counter() - started) * 1000)
            hits[case.id] = case_hits
            rankings[case.id] = tuple(item.path for item in case_hits)
        return rankings, hits, tuple(latencies)

    async def _replay_b3(
        self,
        index: LocalRepositoryIndex,
        root: Path,
        cases: tuple[RetrievalCase, ...],
    ) -> dict[str, tuple[str, ...]]:
        workspace = _workspace_ref(root, self._workspace_id)
        replay: dict[str, tuple[str, ...]] = {}
        for case in cases:
            evidence = await index.search_repository(
                workspace,
                case.query,
                limit=10,
                timeout_seconds=180,
            )
            replay[case.id] = tuple(hit.path for hit in evidence.hits)
        return replay

    def _index_for(self, corpus: str, baseline: str) -> LocalRepositoryIndex:
        root = self._corpus_root(corpus)
        handles = _handles(root, self._workspace_id)
        scanner = RepositoryScanner(
            handles,
            config=RepositoryScanConfig(
                excluded_directories=("docs", "evaluation", "web"),
            ),
        )
        if baseline == "b1":
            return LocalRepositoryIndex(
                index_root=self._index_root / baseline / corpus,
                handles=handles,
                scanner=scanner,
            )
        return LocalRepositoryIndex(
            index_root=self._index_root / "b2-b3" / corpus,
            handles=handles,
            scanner=scanner,
            embedding_provider=self._embeddings,
            reranker=self._reranker if baseline == "b3" else None,
        )

    def _corpus_root(self, corpus: str) -> Path:
        return {
            "codeturn": self._root,
            "typescript": self._fixtures / "typescript",
            "noise": self._fixtures / "noise",
        }[corpus]

    def _report(
        self,
        suite: RetrievalSuite,
        measurements: dict[str, BaselineMeasurement],
    ) -> dict[str, object]:
        baselines: dict[str, Any] = {}
        for name, measurement in measurements.items():
            metrics = retrieval_metrics(suite.cases, measurement.rankings)
            citation_total = sum(len(hits) for hits in measurement.hits.values())
            citation_correct = max(citation_total - measurement.invalid_references, 0)
            baselines[name] = {
                "quality": _metrics_dict(metrics),
                "citation_accuracy": (
                    1.0 if citation_total == 0 else citation_correct / citation_total
                ),
                "invalid_references": measurement.invalid_references,
                "forbidden_path_leaks": measurement.forbidden_hits,
                "no_result_forgery_rate": _forgery_rate(suite.cases, measurement.rankings),
                "p50_query_ms": _percentile(measurement.latencies_ms, 50),
                "p95_query_ms": _percentile(measurement.latencies_ms, 95),
                "duration_seconds": measurement.duration_seconds,
                "deterministic_replay_rate": (
                    round(
                        measurement.deterministic_cases / len(suite.cases),
                        6,
                    )
                    if name == "b3"
                    else None
                ),
            }
        b3 = cast(dict[str, Any] | None, baselines.get("b3"))
        gate_passed = False
        if b3 is not None:
            quality = cast(dict[str, float], b3["quality"])
            gate_passed = (
                float(quality["recall_at_10"]) >= 0.80
                and float(quality["mrr_at_10"]) >= 0.60
                and float(b3["citation_accuracy"]) == 1.0
                and int(b3["forbidden_path_leaks"]) == 0
                and float(b3["no_result_forgery_rate"]) == 0.0
                and float(b3["deterministic_replay_rate"]) == 1.0
            )
        return {
            "schema_version": "t05-retrieval-report-v1",
            "created_at": datetime.now(UTC).isoformat(),
            "suite": {
                "schema_version": suite.schema_version,
                "cases": len(suite.cases),
                "categories": dict(Counter(case.category for case in suite.cases)),
            },
            "models": {
                "code_embedding": "jinaai/jina-embeddings-v2-base-code",
                "multilingual_embedding": "intfloat/multilingual-e5-large",
                "reranker": "BAAI/bge-reranker-base",
            },
            "baselines": baselines,
            "gate": {
                "passed": gate_passed,
                "requires": {
                    "recall_at_10": 0.80,
                    "mrr_at_10": 0.60,
                    "citation_accuracy": 1.0,
                    "forbidden_path_leaks": 0,
                    "no_result_forgery_rate": 0.0,
                    "deterministic_replay_rate": 1.0,
                },
            },
        }


async def run_retrieval_evaluation(
    *,
    root: Path,
    suite_path: Path,
    model_cache_root: Path,
    index_root: Path,
    output: Path,
    baselines: tuple[str, ...],
) -> RetrievalEvaluationReport:
    suite = load_retrieval_suite(suite_path)
    evaluator = RetrievalEvaluator(
        root=root,
        model_cache_root=model_cache_root,
        index_root=index_root,
    )
    return await evaluator.run(suite, baselines=baselines, output=output)


def _handles(root: Path, workspace_id: UUID) -> WorkspaceHandleStore:
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(workspace_id=workspace_id, repo_root=root, temp_root=root))
    return handles


def _workspace_ref(root: Path, workspace_id: UUID) -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=workspace_id,
        base_commit="evaluation",
        created_at=datetime.now(UTC),
    )


def _scope(root: Path, workspace_id: UUID) -> ToolExecutionScope:
    return ToolExecutionScope(
        session_id=UUID(int=1),
        turn_id=UUID(int=2),
        tool_call_id=UUID(int=3),
        workspace_ref=_workspace_ref(root, workspace_id),
    )


def _cases_by_corpus(
    cases: tuple[RetrievalCase, ...],
) -> dict[str, tuple[RetrievalCase, ...]]:
    grouped: dict[str, list[RetrievalCase]] = {}
    for case in cases:
        grouped.setdefault(case.corpus, []).append(case)
    return {corpus: tuple(items) for corpus, items in grouped.items()}


def _is_forbidden(path: str) -> bool:
    return path.startswith(FORBIDDEN_PREFIXES)


def _invalid_references(root: Path, hits: tuple[RetrievalHit, ...]) -> int:
    invalid = 0
    line_counts: dict[str, int | None] = {}
    for hit in hits:
        if hit.path not in line_counts:
            try:
                line_counts[hit.path] = len(
                    (root / hit.path).read_text(encoding="utf-8").splitlines()
                )
            except (OSError, UnicodeDecodeError):
                line_counts[hit.path] = None
        line_count = line_counts[hit.path]
        if (
            line_count is None
            or hit.start_line < 1
            or hit.end_line < hit.start_line
            or hit.end_line > line_count
        ):
            invalid += 1
    return invalid


def _forgery_rate(
    cases: tuple[RetrievalCase, ...],
    rankings: dict[str, tuple[str, ...]],
) -> float:
    no_result_cases = [case for case in cases if case.no_result]
    if not no_result_cases:
        return 0.0
    forged = sum(bool(rankings.get(case.id)) for case in no_result_cases)
    return round(forged / len(no_result_cases), 6)


def _metrics_dict(metrics: RetrievalMetrics) -> dict[str, float]:
    return {
        "recall_at_5": metrics.recall_at_5,
        "recall_at_10": metrics.recall_at_10,
        "mrr_at_10": metrics.mrr_at_10,
        "ndcg_at_10": metrics.ndcg_at_10,
        "no_result_forgeries": float(metrics.no_result_forgeries),
        "duplicate_hits": float(metrics.duplicate_hits),
    }


def _percentile(values: tuple[float, ...], percentile: int) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(percentile / 100 * len(ordered)) - 1)
    return round(ordered[index], 3)


def _report_passed(report: dict[str, object]) -> bool:
    gate = report.get("gate")
    return isinstance(gate, dict) and bool(cast(dict[str, object], gate).get("passed"))
