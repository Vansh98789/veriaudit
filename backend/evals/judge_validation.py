"""Step 4: validate the LLM judge against human labels before trusting it.

Workflow
  1. python -m evals.judge_validation sample   -> writes datasets/judge_labels.jsonl
     with 50 (query, retrieved) pairs from dev runs and an empty "human" field.
  2. A person fills "human": true/false for each pair (open the file, edit).
  3. python -m evals.judge_validation score    -> runs the judge, reports agreement
     and Cohen's kappa, writes runs/judge_validation.json.

The judge is enabled in CI only if agreement >= 0.85 and kappa >= 0.6.
"""

from __future__ import annotations

import json
import random
import sys

from evals.config import DATASETS, RUNS_DIR
from evals.index import load_rows

LABELS = DATASETS / "judge_labels.jsonl"
MIN_AGREEMENT = 0.85
MIN_KAPPA = 0.6


def _desc(text: str) -> str:
    i = text.find("Description:")
    return text[i + 12 : i + 1212].strip() if i >= 0 else text[:1200]


def sample(n: int = 50, seed: int = 7) -> None:
    if LABELS.exists():
        sys.exit(f"{LABELS} exists; refusing to overwrite human labels.")
    rows = {r["chunk_id"]: r for r in load_rows()}
    pairs = []
    for cfg in ("baseline", "hybrid"):
        path = RUNS_DIR / f"dev_{cfg}.json"
        if not path.exists():
            sys.exit(f"run `python -m evals.run_eval --split dev --configs {cfg}` first")
        run = json.loads(path.read_text(encoding="utf-8"))
        for case in run["cases"]:
            for rank, r in enumerate(case["retrieved"][:3]):
                pairs.append((case, rank, r))
    rng = random.Random(seed)
    rng.shuffle(pairs)
    dev = {
        json.loads(line)["id"]: json.loads(line) for line in open(DATASETS / "retrieval_dev.jsonl", encoding="utf-8")
    }
    seen, out = set(), []
    for case, _rank, r in pairs:
        key = (case["id"], r["chunk_id"])
        if key in seen:
            continue
        seen.add(key)
        q = dev[case["id"]]["finding"]
        out.append(
            {
                "pair_id": f"p{len(out) + 1:03d}",
                "query": {"title": q["title"], "description": q["description"]},
                "candidate": {
                    "chunk_id": r["chunk_id"],
                    "title": r["title"],
                    "description": _desc(rows[r["chunk_id"]]["text"]),
                },
                "rule_relevant": r["category"] == case["category"],
                "human": None,
            }
        )
        if len(out) == n:
            break
    with open(LABELS, "w", encoding="utf-8") as f:
        for p in out:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} pairs to {LABELS}; fill in 'human' then run `score`")


def cohen_kappa(a: list[bool], b: list[bool]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def score() -> dict:
    from evals.graders.llm_judge import JUDGE_MODEL, JUDGE_PROVIDER, PROMPT_VERSION, _client, judge_pair

    client = _client()

    pairs = [json.loads(line) for line in open(LABELS, encoding="utf-8") if line.strip()]
    labelled = [p for p in pairs if p["human"] is not None]
    if len(labelled) < len(pairs):
        sys.exit(f"{len(pairs) - len(labelled)} pairs still have human=null")
    human, judge, rule, disagreements, tokens = [], [], [], [], 0
    for p in labelled:
        j = judge_pair(p["query"], p["candidate"], client=client)
        tokens += j["tokens"] or 0
        if j["relevant"] is None:
            j["relevant"] = False
        human.append(bool(p["human"]))
        judge.append(j["relevant"])
        rule.append(bool(p["rule_relevant"]))
        if j["relevant"] != p["human"]:
            disagreements.append(
                {"pair_id": p["pair_id"], "human": p["human"], "judge": j["relevant"], "reason": j["reason"]}
            )
    n = len(human)
    result = {
        "judge": f"{JUDGE_PROVIDER}/{JUDGE_MODEL}",
        "prompt_version": PROMPT_VERSION,
        "n": n,
        "judge_agreement": round(sum(h == j for h, j in zip(human, judge)) / n, 3),
        "judge_kappa": round(cohen_kappa(human, judge), 3),
        "rule_agreement": round(sum(h == r for h, r in zip(human, rule)) / n, 3),
        "rule_kappa": round(cohen_kappa(human, rule), 3),
        "tokens": tokens,
        "disagreements": disagreements,
    }
    result["judge_trusted"] = result["judge_agreement"] >= MIN_AGREEMENT and result["judge_kappa"] >= MIN_KAPPA
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / "judge_validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "disagreements"}, indent=2))
    return result


def label() -> None:
    """Interactive labelling: y = relevant, n = not relevant, s = skip, q = save and quit.

    The rule label is hidden while labelling so it cannot bias the human answer.
    """
    pairs = [json.loads(line) for line in open(LABELS, encoding="utf-8") if line.strip()]
    todo = [p for p in pairs if p["human"] is None]
    print(f"{len(todo)} of {len(pairs)} pairs unlabelled. Same root-cause vulnerability class? [y/n/s/q]")
    try:
        for p in todo:
            print("\n" + "=" * 80)
            print(f"[{p['pair_id']}] QUERY: {p['query']['title']}\n  {p['query']['description'][:500]}")
            print(f"\nCANDIDATE: {p['candidate']['title']}\n  {p['candidate']['description'][:500]}")
            ans = input("\nrelevant? ").strip().lower()
            if ans == "q":
                break
            if ans in ("y", "n"):
                p["human"] = ans == "y"
    finally:
        with open(LABELS, "w", encoding="utf-8") as f:
            for p in pairs:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        print(f"saved; {sum(p['human'] is None for p in pairs)} still unlabelled")


if __name__ == "__main__":
    {"sample": sample, "label": label, "score": score}[sys.argv[1] if len(sys.argv) > 1 else "sample"]()
