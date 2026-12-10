from pathlib import Path

from codeturn.evaluation.retrieval import load_retrieval_suite

ROOT = Path(__file__).resolve().parents[3]


def test_retrieval_suite_has_required_fixed_query_distribution_and_corpora() -> None:
    suite = load_retrieval_suite(ROOT / "evaluation" / "retrieval" / "suite.json")

    assert len(suite.cases) >= 60
    assert {case.corpus for case in suite.cases} == {
        "codeturn",
        "typescript",
        "noise",
    }
    assert sum(case.category == "zh" for case in suite.cases) >= 30
    assert sum(case.category == "en" for case in suite.cases) >= 15
    assert sum(case.category == "exact" for case in suite.cases) >= 10
    assert sum(case.category == "no_result" for case in suite.cases) >= 5
    assert all(
        case.no_result == (case.category == "no_result") for case in suite.cases
    )
    assert all(case.query and case.query.strip() for case in suite.cases)


def test_all_positive_queries_reference_existing_corpus_paths() -> None:
    root = ROOT / "evaluation" / "retrieval"
    suite = load_retrieval_suite(root / "suite.json")
    corpus_roots = {
        "codeturn": ROOT,
        "typescript": root / "fixtures" / "typescript",
        "noise": root / "fixtures" / "noise",
    }

    for case in suite.cases:
        for path in case.expected_paths:
            assert (corpus_roots[case.corpus] / path).is_file(), (case.id, path)
