"""Step 8: thumbs-down -> candidate -> regression test.

    python -m evals.feedback promote   # thumbs-down + trace -> datasets/candidates.jsonl
    (a person reviews each candidate and sets "approved": true / false,
     correcting "category" if the rule taxonomy got it wrong)
    python -m evals.feedback accept    # approved candidates -> datasets/regression.jsonl

The regression set runs in CI (evals.ci_gate). A regression case passes when a
same-category precedent is in the top 5 and none of the precedents the user
rejected is ranked in the top 3.
"""

from __future__ import annotations

import hashlib
import json
import sys

from evals.config import DATASETS
from evals.taxonomy import categorize
from src.observability.tracing import read_traces
from src.routes.feedback import FEEDBACK_FILE

CANDIDATES = DATASETS / "candidates.jsonl"
REGRESSION = DATASETS / "regression.jsonl"


def _read(path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write(path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def promote() -> None:
    traces = {t["trace_id"]: t for t in read_traces()}
    existing = {c["id"] for c in _read(CANDIDATES)} | {c["id"] for c in _read(REGRESSION)}
    new, skipped = [], 0
    for fb in _read(FEEDBACK_FILE):
        if fb["rating"] != "down":
            continue
        cid = "fb-" + hashlib.sha1(f"{fb['trace_id']}:{fb['finding_id']}".encode()).hexdigest()[:10]
        if cid in existing:
            continue
        trace = traces.get(fb["trace_id"])
        span = next(
            (
                s
                for s in (trace or {}).get("spans", [])
                if s["name"] == "rag.finding" and s.get("attrs", {}).get("finding_id") == fb["finding_id"]
            ),
            None,
        )
        if not span or "finding" not in span["attrs"]:
            skipped += 1
            continue
        finding = span["attrs"]["finding"]
        new.append(
            {
                "id": cid,
                "source": "user-feedback",
                "feedback": {k: fb[k] for k in ("ts", "reason", "comment")},
                "trace_id": fb["trace_id"],
                "finding": finding,
                "category": categorize(finding.get("title", ""), finding.get("description", "")),
                "rejected_chunk_ids": span["attrs"].get("retrieved", [])
                if fb["reason"] == "irrelevant_precedent"
                else [],
                "approved": None,
            }
        )
        existing.add(cid)
    _write(CANDIDATES, _read(CANDIDATES) + new)
    print(f"{len(new)} new candidates -> {CANDIDATES} ({skipped} skipped: trace not found)")


def accept() -> None:
    cands = _read(CANDIDATES)
    reg = _read(REGRESSION)
    reg_ids = {r["id"] for r in reg}
    keep, moved = [], 0
    for c in cands:
        if c.get("approved") is True and c["id"] not in reg_ids:
            if c["category"] in ("other", "gas-optimization"):
                print(f"{c['id']}: set a security category before approving")
                keep.append(c)
                continue
            reg.append({k: c[k] for k in ("id", "source", "trace_id", "finding", "category", "rejected_chunk_ids")})
            moved += 1
        elif c.get("approved") is None:
            keep.append(c)
    _write(REGRESSION, reg)
    _write(CANDIDATES, keep)
    print(f"accepted {moved}; regression set now has {len(reg)} cases; {len(keep)} candidates pending")


if __name__ == "__main__":
    {"promote": promote, "accept": accept}[sys.argv[1]]()
