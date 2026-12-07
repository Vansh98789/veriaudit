"""Detection eval: does the production audit find the labelled bug?

    python -m evals.detection.run_detection --split dev --config llm_3k
    python -m evals.detection.run_detection --split test --config llm_24k --confirm-test

Calls the production `analyze_with_llm` (guardrails included) on comment-stripped
SmartBugs Curated contracts. Per-contract results are cached so an interrupted
run resumes. Grading is rule-based (evals/detection/taxonomy.py), $0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

os.environ.setdefault("VERIAUDIT_LANGFUSE", "0")  # eval traffic stays out of the production dashboard

from evals.build_dataset import verify_frozen  # noqa: E402
from evals.config import CACHE_DIR, RUNS_DIR  # noqa: E402
from evals.detection.dataset import load_cases, load_source  # noqa: E402
from evals.detection.taxonomy import CATEGORIES, IGNORED_SEVERITIES, map_finding  # noqa: E402

CONFIGS = {
    # Production today: the model sees the first 3,000 characters.
    "llm_3k": {"max_code_chars": 3000},
    # Lever: show the model the whole contract (24k chars covers every SmartBugs file).
    "llm_24k": {"max_code_chars": 24000},
}

# `function\s*` (not `\s+`): Solidity 0.4 fallbacks are written `function() payable`.
_FUNC = re.compile(r"\b(function\b\s*(\w*)\s*\(|constructor\s*\(|modifier\s+(\w+)|fallback\s*\(|receive\s*\()")


def enclosing_functions(source: str, lines: list[int]) -> set[str]:
    """Names of the functions/modifiers that contain the labelled lines."""
    src_lines = source.split("\n")
    names = set()
    for ln in lines:
        for i in range(min(ln, len(src_lines)) - 1, -1, -1):
            m = _FUNC.search(src_lines[i])
            if m:
                text = m.group(1)
                if text.startswith("function"):
                    names.add(m.group(2) or "fallback")
                elif text.startswith("modifier"):
                    names.add(m.group(3))
                else:
                    names.add(text.split("(")[0].strip())
                break
    return names


def grade(case: dict, source: str, report: dict) -> dict:
    findings = [
        f for f in report.get("findings", [])
        if f.get("source") != "guardrail" and f.get("severity") not in IGNORED_SEVERITIES
    ]
    mapped = [(f, map_finding(f)) for f in findings]
    predicted = {c for _, c in mapped if c}
    detected = case["category"] in predicted
    funcs = enclosing_functions(source, case["lines"])
    localized = False
    if detected and funcs:
        for f, c in mapped:
            if c != case["category"]:
                continue
            # Title + affected_functions only: these are stored per case, so cached runs can be regraded.
            hay = " ".join([*map(str, f.get("affected_functions") or []), f.get("title") or ""]).lower()
            if any(fn.lower() in hay for fn in funcs):
                localized = True
                break
    return {
        "detected": detected,
        "localized": localized,
        "predicted": sorted(predicted),
        "false_categories": sorted(predicted - {case["category"]}),
        "n_findings": len(findings),
        "n_unmapped": sum(1 for _, c in mapped if c is None),
        "label_functions": sorted(funcs),
    }


def run_one(case: dict, cfg: dict) -> dict:
    from src.observability import tracing
    from src.services.llm_service import analyze_with_llm

    source = load_source(case)
    tracing.TRACE_FILE = CACHE_DIR / "detection_traces.jsonl"
    tracing.start_trace("eval.detection", case=case["id"])
    t0 = time.time()
    parse_error = False
    try:
        report = analyze_with_llm(source, {"features": {}, "slither": {}}, max_code_chars=cfg["max_code_chars"])
        error = None
        if report.get("error"):
            # The user would get an empty report: score it as a miss, not an excluded error.
            parse_error = True
    except Exception as e:  # API/transport failure: excluded from scoring, counted separately
        report, error = {"findings": []}, f"{type(e).__name__}: {e}"[:300]
    latency = round(time.time() - t0, 2)
    trace = tracing.end_trace(status="error" if error else "ok") or {}
    out = {"id": case["id"], "category": case["category"], "error": error, "parse_error": parse_error, "latency_s": latency,
           "tokens": trace.get("tokens", {}).get("total", 0),
           "findings": [{k: f.get(k) for k in ("title", "severity", "category", "affected_functions")}
                        for f in report.get("findings", []) if f.get("source") != "guardrail"]}
    if not error:
        out.update(grade(case, source, report))
    return out


def aggregate(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["error"]]
    n = len(ok)
    per_cat: dict[str, list[dict]] = defaultdict(list)
    for r in ok:
        per_cat[r["category"]].append(r)
    tp = sum(r["detected"] for r in ok)
    fp = sum(len(r["false_categories"]) for r in ok)
    total_findings = sum(r["n_findings"] for r in ok) or 1
    return {
        "n": len(rows),
        "scored": n,
        "errors": len(rows) - n,
        "recall": round(tp / n, 3) if n else 0,
        "localization": round(sum(r["localized"] for r in ok) / n, 3) if n else 0,
        "localization_given_detected": round(sum(r["localized"] for r in ok) / tp, 3) if tp else 0,
        "precision_lower_bound": round(tp / (tp + fp), 3) if tp + fp else 0,
        "unparseable_reports": sum(r.get("parse_error", False) for r in ok),
        "unmapped_finding_rate": round(sum(r["n_unmapped"] for r in ok) / total_findings, 3),
        "avg_findings": round(total_findings / n, 2) if n else 0,
        "avg_tokens": round(sum(r["tokens"] for r in ok) / n) if n else 0,
        "p50_latency_s": sorted(r["latency_s"] for r in ok)[n // 2] if n else 0,
        "recall_by_category": {
            c: f"{sum(r['detected'] for r in per_cat[c])}/{len(per_cat[c])}" for c in CATEGORIES if per_cat.get(c)
        },
        "false_category_counts": dict(Counter(fc for r in ok for fc in r["false_categories"]).most_common()),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--config", choices=list(CONFIGS), default="llm_3k")
    ap.add_argument("--confirm-test", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--regrade", action="store_true", help="re-score cached results with the current grader; no API calls")
    args = ap.parse_args()
    problems = verify_frozen()
    if problems:
        raise SystemExit("Dataset check failed: " + "; ".join(problems))
    if args.split == "test" and not args.confirm_test:
        raise SystemExit("The test split is frozen. Pass --confirm-test to run it (this is logged).")

    from src.config.llm import GROQ_MODEL

    cfg = CONFIGS[args.config]
    tag = f"{args.split}_{args.config}_{GROQ_MODEL.replace('/', '-')}"
    case_dir = RUNS_DIR / "detection" / tag
    case_dir.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.split)[: args.limit]
    rows = []
    for i, case in enumerate(cases, 1):
        path = case_dir / f"{case['id']}.json"
        if path.exists():
            row = json.loads(path.read_text(encoding="utf-8"))
            if not row["error"]:
                if args.regrade:
                    row.update(grade(case, load_source(case), {"findings": row["findings"]}))
                    path.write_text(json.dumps(row, indent=1), encoding="utf-8")
                rows.append(row)
                continue
        if args.regrade:
            continue  # regrade never calls the API
        row = run_one(case, cfg)
        if row["error"] and "per day" in row["error"]:
            # Daily quota exhausted: stop instead of recording dozens of errors. Rerun later to resume.
            print(f"[{i}/{len(cases)}] daily token quota reached; stopping. Rerun the same command to resume.", flush=True)
            break
        path.write_text(json.dumps(row, indent=1), encoding="utf-8")
        rows.append(row)
        print(f"[{i}/{len(cases)}] {case['id']}: {'ERR ' + row['error'] if row['error'] else ('hit' if row['detected'] else 'miss')}", flush=True)
    summary = {"split": args.split, "config": args.config, "model": GROQ_MODEL, **cfg,
               "timestamp": datetime.now(timezone.utc).isoformat(), "complete": len(rows) == len(cases),
               **aggregate(rows)}
    (RUNS_DIR / "detection" / f"{tag}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if args.split == "test":
        with open(RUNS_DIR / "test_runs.log", "a", encoding="utf-8") as f:
            f.write(f"{summary['timestamp']}\tdetection:{tag}\t{json.dumps({k: summary[k] for k in ('recall', 'localization', 'precision_lower_bound')})}\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
