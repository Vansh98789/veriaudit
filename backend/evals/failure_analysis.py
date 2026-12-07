"""Step 1: name the root cause of every baseline retrieval failure.

A failure is a dev case with no same-category precedent in the top 5. Each
failure gets every diagnostic signal that applies, and a primary cause chosen
by the priority order below. Signals are measured, not guessed:

  index-drop      A same-category doc would rank in the top 5 if every chunk
                  were indexed, but it was dropped by the chunk_id collision.
  noise-crowding  3+ of the top 5 are Gas/QA/unlabelled reports.
  stub-docs       2+ of the top 5 have an empty or near-empty description, so
                  they match on the shared "Title/Severity/Description" template.
  lexical-miss    BM25 on the same index ranks a same-category doc in its top 5
                  while dense retrieval does not.
  unexplained     None of the above; needs manual reading.

    python -m evals.failure_analysis          # writes docs/eval/01-failure-analysis.md
"""

from __future__ import annotations

import json
import re
from collections import Counter

import numpy as np

from evals.config import DATASETS, DOCS_EVAL, RUNS_DIR
from evals.configs import CONFIGS
from evals.index import Index, _tokens, load_rows, query_text_for
from evals.run_eval import load_cases

PRIORITY = ["index-drop", "noise-crowding", "stub-docs", "lexical-miss", "unexplained"]
MANUAL_LABELS = DATASETS / "failure_manual_labels.json"
NOISE = {"Gas", "QA", ""}


def _desc_len(text: str) -> int:
    m = re.search(r"Description:\s*(.*?)(?:\n\s*Proof of Concept:|\n\s*Recommendation:|\Z)", text, re.DOTALL)
    return len(m.group(1).strip()) if m else len(text)


def analyse() -> dict:
    index = Index(load_rows())
    cases = load_cases("dev")
    base = CONFIGS["baseline"]
    deployed = index.member_mask(base)
    unique = index.member_mask(CONFIGS["fix_ids"])
    cats = np.array([r["category"] for r in index.rows])
    contests = np.array([r["contest"] for r in index.rows])
    desc_len = np.array([_desc_len(r["text"]) for r in index.rows])
    texts = [query_text_for(c, base) for c in cases]
    vecs = index.embed_queries(texts)
    bm25 = index.bm25(base.doc_view)
    manual = json.loads(MANUAL_LABELS.read_text(encoding="utf-8")) if MANUAL_LABELS.exists() else {}

    rows, failures = [], []
    for case, qtext, qvec in zip(cases, texts, vecs):
        own = contests == case["contest"]
        gold = cats == case["category"]
        top = index.search(qvec, qtext, base, deployed, top_k=5, exclude_contest=case["contest"])
        if any(gold[i] for i in top):
            rows.append({"id": case["id"], "pass": True})
            continue
        signals = {}
        # index-drop: counterfactual over the full corpus with the same text format
        full_top = index.search(qvec, qtext, base, unique, top_k=5, exclude_contest=case["contest"])
        dropped_hits = [i for i in full_top if gold[i] and not deployed[i]]
        if dropped_hits:
            signals["index-drop"] = f"{len(dropped_hits)} relevant doc(s) in full-corpus top 5 were never indexed"
        n_noise = sum(index.rows[i]["severity"] in NOISE for i in top)
        if n_noise >= 3:
            signals["noise-crowding"] = f"{n_noise}/5 retrieved are Gas/QA/unlabelled"
        n_stub = sum(desc_len[i] < 80 for i in top)
        if n_stub >= 2:
            signals["stub-docs"] = f"{n_stub}/5 retrieved have a description under 80 chars"
        lex = bm25.scores(_tokens(qtext))
        lex = np.where(deployed & ~own, lex, -np.inf)
        lex_top = [int(i) for i in np.argsort(-lex)[:5] if lex[i] > 0]
        if any(gold[i] for i in lex_top):
            signals["lexical-miss"] = "BM25 finds a same-category doc in its top 5"
        primary = next((p for p in PRIORITY if p in signals), "unexplained")
        manual_note = None
        if primary == "unexplained" and case["id"] in manual:
            primary = manual[case["id"]]["cause"]
            manual_note = manual[case["id"]]["note"]
        rec = {
            "id": case["id"],
            "pass": False,
            "category": case["category"],
            "title": case["finding"]["title"],
            "primary": primary,
            "manual_note": manual_note,
            "signals": signals,
            "gold_in_deployed_index": int((gold & deployed & ~own).sum()),
            "gold_in_full_corpus": int((gold & unique & ~own).sum()),
            "retrieved": [(index.rows[i]["title"][:70], index.rows[i]["severity"], index.rows[i]["category"]) for i in top],
        }
        rows.append(rec)
        failures.append(rec)

    result = {
        "n": len(cases),
        "failures": len(failures),
        "primary_counts": dict(Counter(f["primary"] for f in failures).most_common()),
        "signal_counts": dict(Counter(s for f in failures for s in f["signals"]).most_common()),
        "by_category": dict(Counter(f["category"] for f in failures).most_common()),
        "index_coverage": {"deployed": int(deployed.sum()), "full": int(unique.sum())},
        "cases": rows,
    }
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / "failure_analysis.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def write_doc(r: dict) -> None:
    fails = [c for c in r["cases"] if not c["pass"]]
    named = sum(v for k, v in r["primary_counts"].items() if k != "unexplained")
    causes = [k for k in r["primary_counts"] if k != "unexplained"]
    lines = [
        "# Step 1: Failure analysis",
        "",
        f"**Headline:** {len(causes)} named root causes explain {named} of {r['failures']} baseline failures "
        f"({r['n']} dev cases, hit@5 = {(r['n'] - r['failures']) / r['n']:.0%}).",
        "",
        "Generated by `python -m evals.failure_analysis` from the deployed configuration. "
        f"{named - sum(1 for c in fails if c.get('manual_note'))} failures are labelled by measured rule signals "
        "(`backend/evals/failure_analysis.py`); "
        f"{sum(1 for c in fails if c.get('manual_note'))} had no signal and were labelled by reading them "
        "(marked *Manual* below).",
        "",
        "## Index coverage",
        "",
        f"The live pgvector table holds **{r['index_coverage']['deployed']:,} of {r['index_coverage']['full']:,}** chunks. "
        "The old chunker built `chunk_id` as `source_issueid`, which repeats across contests (issue #42 exists in many "
        "contests), and the loader used `ON CONFLICT (chunk_id) DO NOTHING`, so every repeat was silently skipped.",
        "",
        "## Primary cause per failure",
        "",
        "| Root cause | Failures | What it means |",
        "|---|---|---|",
    ]
    meaning = {
        "index-drop": "Relevant precedents exist in the corpus but were never indexed.",
        "noise-crowding": "Gas/QA/unlabelled reports fill the top 5.",
        "stub-docs": "Chunks with empty descriptions match on template text alone.",
        "lexical-miss": "Exact terms (function names, protocol words) found by BM25 but missed by dense search.",
        "label-error": "Manual: the rule taxonomy mislabelled the query; retrieval was reasonable. A grader bug, not a retriever bug.",
        "topic-over-mechanism": "Manual: results share the subject (fees, pools) but not the attack mechanism.",
        "unexplained": "No measured signal and no manual label yet.",
    }
    for k, v in r["primary_counts"].items():
        lines.append(f"| {k} | {v} | {meaning[k]} |")
    lines += [
        "",
        "Signals overlap; a case can show several. Counts of every signal (not just primary):",
        "",
        "| Signal | Cases |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in r["signal_counts"].items()]
    lines += ["", "## Failures by vulnerability category", "", "| Category | Failures |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in r["by_category"].items()]
    lines += ["", "## Examples", ""]
    shown = set()
    for f in fails:
        if f["primary"] in shown:
            continue
        shown.add(f["primary"])
        lines += [
            f"### {f['primary']}: `{f['id']}` ({f['category']})",
            "",
            f"Query: *{f['title']}*",
            "",
            f"Signals: {'; '.join(f'{k}: {v}' for k, v in f['signals'].items()) or 'none'}",
            "",
            *([f"Manual note: {f['manual_note']}", ""] if f.get("manual_note") else []),
            f"Same-category docs available: {f['gold_in_deployed_index']} indexed, {f['gold_in_full_corpus']} in the full corpus.",
            "",
            "| Retrieved title | Severity | Category |",
            "|---|---|---|",
        ]
        lines += [f"| {t} | {s or '(none)'} | {c} |" for t, s, c in f["retrieved"]]
        lines.append("")
    lines += [
        "## How the causes map to fixes",
        "",
        "Each cause became one tuning lever in Step 5, applied one at a time so each change in score has a single cause:",
        "",
        "| Cause | Lever | Config |",
        "|---|---|---|",
        "| index-drop | Globally unique `chunk_id` (`source:contest:issue`) | `fix_ids` |",
        "| noise-crowding | Exclude Gas/QA/unlabelled reports from security retrieval | `filter_noise` |",
        "| stub-docs | Embed title + cleaned description instead of the labelled template | `clean_views` |",
        "| lexical-miss | Hybrid dense + BM25 with reciprocal rank fusion | `hybrid` |",
        "| topic-over-mechanism | Same levers; measured whether cleaner views help | `clean_views`, `hybrid` |",
        "| label-error | Not fixed by tuning. Taxonomy is frozen with the test split; motivates the validated LLM judge (Step 4) | n/a |",
        "",
        "Rules (index-drop, noise-crowding, stub-docs, lexical-miss) are applied first. Cases with no rule signal were "
        "read by hand and labelled in `backend/evals/datasets/failure_manual_labels.json`.",
    ]
    DOCS_EVAL.mkdir(parents=True, exist_ok=True)
    (DOCS_EVAL / "01-failure-analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    res = analyse()
    write_doc(res)
    print(json.dumps({k: v for k, v in res.items() if k != "cases"}, indent=1))
