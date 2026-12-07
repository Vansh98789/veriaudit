"""Detection dataset: SmartBugs Curated (143 vulnerable contracts, Apache-2.0).

Only labels are committed (datasets/detection_{dev,test}.jsonl). Contract source
is fetched at a pinned upstream commit into evals/.cache/, then every comment
is blanked before the model sees it, because the upstream files annotate the
answer (`// <yes> <report> REENTRANCY`, `@vulnerable_at_lines: 54`, comments such
as "an underflow can be caused here"). Blanking keeps line numbers unchanged.

    python -m evals.detection.dataset fetch
    python -m evals.detection.dataset build     # once; refuses if the manifest has a detection entry
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict

from evals.config import CACHE_DIR, DATASETS, MANIFEST_PATH

REPO = "https://github.com/smartbugs/smartbugs-curated.git"
COMMIT = "230e649123477eff332742a59a1c7cc6dc286cab"
SRC_DIR = CACHE_DIR / "smartbugs-curated"
DEV = DATASETS / "detection_dev.jsonl"
TEST = DATASETS / "detection_test.jsonl"
SEED = "veriaudit-detection-v1"


def fetch() -> None:
    if not SRC_DIR.exists():
        subprocess.run(["git", "clone", REPO, str(SRC_DIR)], check=True)
    subprocess.run(["git", "-C", str(SRC_DIR), "fetch", "--depth", "1", "origin", COMMIT], check=False)
    subprocess.run(["git", "-C", str(SRC_DIR), "checkout", "--quiet", COMMIT], check=True)
    print(f"SmartBugs Curated at {COMMIT} in {SRC_DIR}")


def strip_comments(src: str) -> str:
    """Blank // and /* */ comments (string-literal aware), preserving every newline."""
    out, i, n = [], 0, len(src)
    while i < n:
        c, nxt = src[i], src[i + 1] if i + 1 < n else ""
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            out.append(src[i : j + 1])
            i = j + 1
        elif c == "/" and nxt == "/":
            j = src.find("\n", i)
            j = n if j == -1 else j
            out.append(" " * (j - i))
            i = j
        elif c == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            j = n if j == -1 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in src[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def load_source(case: dict) -> str:
    raw = (SRC_DIR / case["path"]).read_text(encoding="utf-8", errors="replace")
    return strip_comments(raw)


def _h(s: str) -> int:
    return int(hashlib.sha256(f"{SEED}|{s}".encode()).hexdigest(), 16)


def build() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if "detection_dev" in manifest["splits"]:
        sys.exit("detection splits are frozen in MANIFEST.json; remove those entries deliberately to rebuild")
    labels = json.loads((SRC_DIR / "vulnerabilities.json").read_text(encoding="utf-8"))
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for item in labels:
        vulns = item["vulnerabilities"]
        cat = vulns[0]["category"]
        by_cat[cat].append({
            "id": item["path"].replace("dataset/", "").replace("/", "__").removesuffix(".sol"),
            "path": item["path"],
            "pragma": item.get("pragma"),
            "category": cat,
            "lines": sorted({ln for v in vulns for ln in v["lines"]}),
            "upstream_source": item.get("source"),
        })
    splits = {"dev": [], "test": []}
    # Stratified alternate assignment in hash order: each category split roughly in half.
    for cat in sorted(by_cat):
        for k, case in enumerate(sorted(by_cat[cat], key=lambda c: _h(c["id"]))):
            splits["dev" if k % 2 == 0 else "test"].append(case)
    for split, path in (("dev", DEV), ("test", TEST)):
        with open(path, "w", encoding="utf-8") as f:
            for c in splits[split]:
                f.write(json.dumps(c) + "\n")
        manifest["splits"][f"detection_{split}"] = {
            "file": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "n": len(splits[split]),
            "upstream": {"repo": REPO, "commit": COMMIT, "license": "Apache-2.0"},
            "categories": dict(Counter(c["category"] for c in splits[split])),
        }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for s in ("dev", "test"):
        print(s, manifest["splits"][f"detection_{s}"]["n"], manifest["splits"][f"detection_{s}"]["categories"])


def load_cases(split: str) -> list[dict]:
    path = DEV if split == "dev" else TEST
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if __name__ == "__main__":
    {"fetch": fetch, "build": build}[sys.argv[1]]()
