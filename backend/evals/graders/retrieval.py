"""Step 3: rule-based retrieval grader. Cost: $0, no LLM, fully deterministic.

A retrieved past finding is relevant when its taxonomy category equals the
query's category. Metrics are computed per case so failures can be inspected.
"""

from __future__ import annotations

NOISE_SEVERITIES = {"Gas", "QA", ""}


def grade_case(query_category: str, ranked: list[dict], gold_available: int) -> dict:
    """ranked: retrieved rows, best first. gold_available: relevant docs in the searchable index."""
    rel = [r["category"] == query_category for r in ranked]

    def hit(k: int) -> bool:
        return any(rel[:k])

    first = next((i for i, v in enumerate(rel[:10]) if v), None)
    top5 = ranked[:5]
    return {
        "hit@1": hit(1),
        "hit@3": hit(3),
        "hit@5": hit(5),
        "mrr@10": 0.0 if first is None else 1.0 / (first + 1),
        "precision@5": (sum(rel[:5]) / len(top5)) if top5 else 0.0,
        "noise@5": (sum(r["severity"] in NOISE_SEVERITIES for r in top5) / len(top5)) if top5 else 0.0,
        "gold_in_index": gold_available,
    }


def bootstrap_ci(values: list[float], iters: int = 2000, seed: int = 0) -> tuple[float, float]:
    """95% percentile bootstrap CI of the mean. With n=50 one case moves hit@k by 0.02."""
    import random

    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iters))
    return round(means[int(0.025 * iters)], 3), round(means[int(0.975 * iters) - 1], 3)


def aggregate(per_case: list[dict]) -> dict:
    n = len(per_case)
    keys = ["hit@1", "hit@3", "hit@5", "mrr@10", "precision@5", "noise@5"]
    out = {k: round(sum(float(c[k]) for c in per_case) / n, 4) for k in keys}
    for k in ("hit@5", "mrr@10"):
        out[f"{k}_ci95"] = bootstrap_ci([float(c[k]) for c in per_case])
    out["n"] = n
    out["cases_without_gold_in_index"] = sum(1 for c in per_case if c["gold_in_index"] == 0)
    return out
