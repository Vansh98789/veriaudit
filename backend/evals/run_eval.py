"""Run the retrieval eval for one or more named configs.

    python -m evals.run_eval --split dev --configs baseline fix_ids
    python -m evals.run_eval --split test --configs hybrid --confirm-test

The test split is frozen. Running it requires --confirm-test, and every test run
is appended to evals/runs/test_runs.log so peeking is visible in review.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

import numpy as np

from evals.build_dataset import verify_frozen
from evals.config import DEV_PATH, RUNS_DIR, TEST_PATH
from evals.configs import CONFIGS
from evals.graders.retrieval import aggregate, grade_case
from evals.index import Index, RetrievalConfig, load_rows, query_text_for


def load_cases(split: str) -> list[dict]:
    path = DEV_PATH if split == "dev" else TEST_PATH
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def evaluate(index: Index, cfg: RetrievalConfig, cases: list[dict], top_k: int = 10) -> dict:
    mask = index.member_mask(cfg)
    texts = [query_text_for(c, cfg) for c in cases]
    qvecs = index.embed_queries(texts)
    per_case = []
    cats = np.array([r["category"] for r in index.rows])
    contests = np.array([r["contest"] for r in index.rows])
    for case, qtext, qvec in zip(cases, texts, qvecs):
        ids = index.search(qvec, qtext, cfg, mask, top_k=top_k, exclude_contest=case["contest"])
        ranked = [index.rows[i] for i in ids]
        gold = int(((cats == case["category"]) & mask & (contests != case["contest"])).sum())
        g = grade_case(case["category"], ranked, gold)
        g.update(
            id=case["id"],
            category=case["category"],
            title=case["finding"]["title"],
            retrieved=[
                {"chunk_id": r["chunk_id"], "title": r["title"], "severity": r["severity"], "category": r["category"]}
                for r in ranked[:5]
            ],
        )
        per_case.append(g)
    return {"config": cfg.to_dict(), "metrics": aggregate(per_case), "cases": per_case}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--configs", nargs="+", default=["baseline"])
    ap.add_argument("--confirm-test", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    problems = verify_frozen()
    if problems:
        raise SystemExit("Dataset check failed: " + "; ".join(problems))
    if args.split == "test" and not args.confirm_test:
        raise SystemExit("The test split is frozen. Pass --confirm-test to run it (this is logged).")

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    index = Index(load_rows())
    cases = load_cases(args.split)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    print(
        f"{'config':14s} {'hit@1':>6s} {'hit@3':>6s} {'hit@5':>6s} {'mrr@10':>7s} {'p@5':>6s} {'noise@5':>8s} {'no-gold':>8s}"
    )
    for name in args.configs:
        t0 = time.time()
        result = evaluate(index, CONFIGS[name], cases)
        m = result["metrics"]
        print(
            f"{name:14s} {m['hit@1']:6.2f} {m['hit@3']:6.2f} {m['hit@5']:6.2f} {m['mrr@10']:7.3f} "
            f"{m['precision@5']:6.2f} {m['noise@5']:8.2f} {m['cases_without_gold_in_index']:8d}  ({time.time() - t0:.1f}s)"
        )
        out = RUNS_DIR / f"{args.split}_{name}{('_' + args.tag) if args.tag else ''}.json"
        out.write_text(json.dumps({"split": args.split, "timestamp": stamp, **result}, indent=1), encoding="utf-8")
        if args.split == "test":
            with open(RUNS_DIR / "test_runs.log", "a", encoding="utf-8") as f:
                f.write(f"{stamp}\t{name}\t{json.dumps(m)}\n")


if __name__ == "__main__":
    main()
