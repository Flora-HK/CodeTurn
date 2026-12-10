from codeturn.evaluation.retrieval import RetrievalCase, retrieval_metrics


def test_retrieval_metrics_use_path_relevance_and_standard_ranking_formulas() -> None:
    metrics = retrieval_metrics(
        (
            RetrievalCase(
                id="exact-01",
                corpus="typescript",
                category="exact",
                query="rank",
                expected_paths=("src/ranking.ts",),
                no_result=False,
            ),
        ),
        {"exact-01": ("src/other.ts", "src/ranking.ts", "src/ranking.ts")},
    )

    assert metrics.cases == 1
    assert metrics.recall_at_5 == 1.0
    assert metrics.recall_at_10 == 1.0
    assert metrics.mrr_at_10 == 0.5
    assert metrics.ndcg_at_10 < 1.0


def test_retrieval_metrics_detect_no_result_forgery_and_duplicate_hits() -> None:
    cases = (
        RetrievalCase(
            id="none-01",
            corpus="noise",
            category="no_result",
            query="不存在的能力",
            expected_paths=(),
            no_result=True,
        ),
        RetrievalCase(
            id="exact-02",
            corpus="typescript",
            category="exact",
            query="cache",
            expected_paths=("src/cache.ts",),
            no_result=False,
        ),
    )

    metrics = retrieval_metrics(
        cases,
        {
            "none-01": ("vendor/leak.ts",),
            "exact-02": ("src/cache.ts", "src/cache.ts"),
        },
    )

    assert metrics.no_result_forgeries == 1
    assert metrics.duplicate_hits == 1
