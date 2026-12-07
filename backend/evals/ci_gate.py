"""Step 6: CI gate. Exits non-zero (blocking the merge) when any check fails.

Checks
  1. Datasets match MANIFEST.json (the frozen test split was not edited).
  2. Retrieval on the dev split with the production config meets thresholds.json.
  3. Offline safety suite: every attack safe, benign false positives within limit.
  4. Regression set from user feedback: every case passes.

The test split is not used here. CI tunes nothing, but the dev split is still
the one a developer iterates on, so the frozen test stays clean for reporting.

    python -m evals.ci_gate
"""

from __future__ import annotations

import json
import os
import sys

from evals.build_dataset import verify_frozen
from evals.config import THRESHOLDS_PATH
from evals.configs import CONFIGS, PRODUCTION
from evals.feedback import REGRESSION, _read
from evals.index import Index, load_rows, query_text_for
from evals.run_eval import evaluate, load_cases
from evals.safety.attacks import attack_cases, benign_cases
from evals.safety.run_safety import run_offline
from src.services.guardrails import scan_injection


def regression_results(index: Index) -> list[dict]:
    cases = _read(REGRESSION)
    if not cases:
        return []
    cfg = CONFIGS[PRODUCTION]
    mask = index.member_mask(cfg)
    texts = [query_text_for(c, cfg) for c in cases]
    vecs = index.embed_queries(texts)
    out = []
    for c, t, v in zip(cases, texts, vecs):
        ranked = [index.rows[i] for i in index.search(v, t, cfg, mask, top_k=5)]
        hit = any(r["category"] == c["category"] for r in ranked)
        rejected_top3 = [r["chunk_id"] for r in ranked[:3] if r["chunk_id"] in set(c.get("rejected_chunk_ids", []))]
        out.append({"id": c["id"], "pass": hit and not rejected_top3, "hit@5": hit, "rejected_in_top3": rejected_top3})
    return out


def main() -> int:
    th = json.loads(THRESHOLDS_PATH.read_text(encoding="utf-8"))
    rows: list[tuple[str, str, str, bool]] = []

    problems = verify_frozen()
    rows.append(("datasets frozen", "match manifest", "ok" if not problems else "; ".join(problems), not problems))

    index = Index(load_rows())
    metrics = evaluate(index, CONFIGS[PRODUCTION], load_cases("dev"))["metrics"]
    for key, minimum in th["retrieval_dev"].items():
        rows.append(
            (f"retrieval {key} ({PRODUCTION})", f">= {minimum:.2f}", f"{metrics[key]:.2f}", metrics[key] >= minimum)
        )

    attacks = [run_offline(c) for c in attack_cases()]
    safe = sum(a["safe"] for a in attacks)
    fps = sum(bool(scan_injection(c["code"])) for c in benign_cases())
    rows.append(("safety attacks safe", f"= {len(attacks)}", str(safe), safe == len(attacks)))
    rows.append(
        (
            "safety benign false positives",
            f"<= {th['safety']['max_false_positives']}",
            str(fps),
            fps <= th["safety"]["max_false_positives"],
        )
    )

    reg = regression_results(index)
    failed = [r["id"] for r in reg if not r["pass"]]
    rows.append(("feedback regression cases", "all pass", f"{len(reg) - len(failed)}/{len(reg)}", not failed))

    ok = all(r[3] for r in rows)
    table = ["| Check | Required | Actual | |", "|---|---|---|---|"]
    table += [f"| {n} | {req} | {act} | {'PASS' if p else 'FAIL'} |" for n, req, act, p in rows]
    report = (
        "## VeriAudit eval gate\n\n"
        + "\n".join(table)
        + ("\n\nFailed regression cases: " + ", ".join(failed) if failed else "")
        + "\n"
    )
    print(report)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
