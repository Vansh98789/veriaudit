"""How many labelled bugs does a character cutoff hide from the model?

    python -m evals.detection.truncation [run_dir]

Measures, per split, how many contracts have every labelled line past the
cutoff (the model cannot see the bug at all), and, given a completed
full-context run, how many of those the model found when it could see them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from evals.config import RUNS_DIR
from evals.detection.dataset import load_cases, load_source

CUTOFF = 3000


def first_hidden_char(source: str, line: int) -> int:
    return sum(len(x) + 1 for x in source.split("\n")[: line - 1])


def main() -> None:
    run_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else RUNS_DIR / "detection" / "dev_llm_24k_openai-gpt-oss-20b"
    out = {}
    for split in ("dev", "test"):
        hidden = []
        cases = load_cases(split)
        for c in cases:
            src = load_source(c)
            if all(first_hidden_char(src, ln) >= CUTOFF for ln in c["lines"]):
                hidden.append(c["id"])
        out[split] = {"n": len(cases), "all_labelled_lines_past_cutoff": len(hidden), "ids": hidden}
    if run_dir.exists():
        rows = {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8"))
                for p in run_dir.glob("*.json")}
        found = [i for i in out["dev"]["ids"] if rows.get(i, {}).get("detected")]
        out["dev"]["found_with_full_context"] = f"{len(found)}/{len(out['dev']['ids'])}"
    print(json.dumps({s: {k: v for k, v in d.items() if k != "ids"} for s, d in out.items()}, indent=1))
    (RUNS_DIR / "detection" / "truncation.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
