import json

from evals.build_dataset import verify_frozen
from evals.config import DEV_PATH, TEST_PATH
from evals.graders.retrieval import aggregate, grade_case
from evals.judge_validation import cohen_kappa
from evals.taxonomy import categorize


def test_taxonomy_basic_categories():
    assert categorize("Reentrancy in withdraw allows draining") == "reentrancy"
    assert categorize("Chainlink oracle returns stale price") == "oracle-price"
    assert categorize("Missing access control on setOwner") == "access-control"
    assert categorize("Use custom errors to save gas") == "gas-optimization"
    assert categorize("Anything at all", severity="Gas") == "gas-optimization"
    assert categorize("Unclear title with no keywords") == "other"


def test_grade_case_metrics():
    ranked = [{"category": "x", "severity": "High"}, {"category": "reentrancy", "severity": "Gas"}] + [
        {"category": "x", "severity": "High"}
    ] * 3
    g = grade_case("reentrancy", ranked, gold_available=5)
    assert (g["hit@1"], g["hit@3"], g["hit@5"]) == (False, True, True)
    assert g["mrr@10"] == 0.5
    assert g["precision@5"] == 0.2
    assert g["noise@5"] == 0.2
    agg = aggregate([g, grade_case("reentrancy", [], gold_available=0)])
    assert agg["hit@5"] == 0.5 and agg["cases_without_gold_in_index"] == 1


def test_frozen_splits_are_intact_and_disjoint():
    assert verify_frozen() == []
    dev = [json.loads(line) for line in open(DEV_PATH, encoding="utf-8")]
    test = [json.loads(line) for line in open(TEST_PATH, encoding="utf-8")]
    assert len(dev) == 50 and len(test) == 50
    assert not {c["contest"] for c in dev} & {c["contest"] for c in test}
    # The label must not be inside the query text.
    assert all(c["finding"]["category"] == "" for c in dev + test)


def test_cohen_kappa():
    assert cohen_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert abs(cohen_kappa([True, True, False, False], [True, False, True, False])) < 1e-9
