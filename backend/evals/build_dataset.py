"""Step 2: build 50 dev + 50 frozen test retrieval cases.

Design rules that stop tuning from leaking into the reported score:
  * Contests are assigned to exactly one split by hash, so no contest appears in
    both dev and test.
  * Each case is evaluated with its own contest removed from the index
    (leave-one-contest-out), the way a brand-new contract would be audited.
  * The test file is hashed into MANIFEST.json. `verify_frozen()` fails if it
    changes, and this script refuses to rebuild once a manifest exists.
  * Cases are drawn evenly across vulnerability categories (round-robin).

Run:  python -m evals.build_dataset
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict

from evals.config import DATASETS, DEV_PATH, MANIFEST_PATH, TEST_PATH
from evals.index import load_rows
from evals.taxonomy import QUERY_CATEGORIES

N_PER_SPLIT = 50
SEED = "veriaudit-eval-v1"


def _h(*parts: str) -> int:
    return int(hashlib.sha256(("|".join((SEED, *parts))).encode()).hexdigest(), 16)


def _section(text: str, name: str, stop: tuple[str, ...]) -> str:
    stops = "|".join(stop)
    m = re.search(rf"{name}:\s*(.*?)(?:\n\s*(?:{stops}):|\Z)", text, re.DOTALL)
    return m.group(1).strip() if m else ""


def _case(row: dict, split: str, n: int) -> dict:
    desc = _section(row["text"], "Description", ("Proof of Concept", "Recommendation"))[:1500]
    rec = _section(row["text"], "Recommendation", ("Description", "Proof of Concept"))[:600]
    return {
        "id": f"{split}-{n:03d}",
        "split": split,
        "chunk_id": row["chunk_id"],
        "contest": row["contest"],
        "category": row["category"],
        "source_url": row["source_url"],
        "finding": {
            "title": row["title"],
            # Category is left empty on purpose: it is the label being predicted,
            # and putting it in the query would leak the answer.
            "category": "",
            "severity": row["severity"],
            "description": desc,
            "recommendation": rec,
        },
    }


def build() -> None:
    if MANIFEST_PATH.exists():
        sys.exit("MANIFEST.json exists: the test split is frozen. Delete it deliberately to rebuild.")

    rows = load_rows()
    pool = [
        r
        for r in rows
        if r["category"] in QUERY_CATEGORIES
        and r["severity"] in {"High", "Medium", "Low"}
        and len(_section(r["text"], "Description", ("Proof of Concept", "Recommendation"))) >= 150
    ]
    by_split: dict[str, dict[str, list[dict]]] = {"dev": defaultdict(list), "test": defaultdict(list)}
    for r in pool:
        split = "dev" if _h("contest", r["contest"]) % 2 == 0 else "test"
        by_split[split][r["category"]].append(r)

    DATASETS.mkdir(parents=True, exist_ok=True)
    files = {"dev": DEV_PATH, "test": TEST_PATH}
    manifest = {"seed": SEED, "frozen": True, "splits": {}}
    for split, cats in by_split.items():
        for lst in cats.values():
            lst.sort(key=lambda r: _h("row", r["chunk_id"]))
        chosen: list[dict] = []
        used_titles: set[str] = set()
        order = sorted(cats)
        i = 0
        while len(chosen) < N_PER_SPLIT and any(cats[c] for c in order):
            cat = order[i % len(order)]
            i += 1
            while cats[cat]:
                r = cats[cat].pop(0)
                if r["title"].strip().lower() in used_titles:
                    continue
                used_titles.add(r["title"].strip().lower())
                chosen.append(r)
                break
        cases = [_case(r, split, n + 1) for n, r in enumerate(chosen)]
        with open(files[split], "w", encoding="utf-8") as f:
            for c in cases:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        manifest["splits"][split] = {
            "file": files[split].name,
            "sha256": hashlib.sha256(files[split].read_bytes()).hexdigest(),
            "n": len(cases),
            "contests": sorted({c["contest"] for c in cases}),
            "categories": dict(Counter(c["category"] for c in cases)),
        }
    overlap = set(manifest["splits"]["dev"]["contests"]) & set(manifest["splits"]["test"]["contests"])
    assert not overlap, f"contest leakage between splits: {overlap}"
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for s, v in manifest["splits"].items():
        print(f"{s}: {v['n']} cases, {len(v['contests'])} contests, categories={v['categories']}")


def verify_frozen() -> list[str]:
    """Return a list of problems; empty means the datasets match the manifest."""
    if not MANIFEST_PATH.exists():
        return ["MANIFEST.json missing"]
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    problems = []
    for split, meta in manifest["splits"].items():
        path = DATASETS / meta["file"]
        if not path.exists():
            problems.append(f"{split}: {meta['file']} missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            problems.append(f"{split}: {meta['file']} changed since it was frozen")
    return problems


if __name__ == "__main__":
    build()
