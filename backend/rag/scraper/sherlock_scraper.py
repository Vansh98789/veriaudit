"""
Sherlock audit scraper — pulls findings from GitHub judging repos.

Why GitHub instead of audits.sherlock.xyz?
  The website is a React SPA; requests+BeautifulSoup only see the JS
  bundle.  Every Sherlock contest has a public *-judging repo at
  github.com/sherlock-audit/ whose README.md is a single markdown file
  containing ALL findings with severity labels, summaries, and PoCs.

Usage:
    # unauthenticated  (~60 req/hr) — fine for a first run
    uv run rag/scraper/sherlock_scraper.py

    # authenticated   (~5 000 req/hr) — set GITHUB_TOKEN env var
    GITHUB_TOKEN=ghp_xxx uv run rag/scraper/sherlock_scraper.py
"""

import os, re, time, json, logging
from pathlib import Path
import requests

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── config ────────────────────────────────────────────────────────────────────
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")  # optional but recommended
ORG = "sherlock-audit"
OUTPUT_DIR = Path("rag/data/raw/sherlock")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MAX_REPOS = 200  # set None to scrape everything
SLEEP_BETWEEN = 0.5  # seconds between requests (be polite)

HEADERS = {"Accept": "application/vnd.github+json"}
if GITHUB_TOKEN:
    HEADERS["Authorization"] = f"Bearer {GITHUB_TOKEN}"

# ── helpers ───────────────────────────────────────────────────────────────────


def gh_get(url: str, params: dict | None = None) -> dict | list:
    """GET a GitHub API endpoint with basic retry on rate-limit."""
    for attempt in range(4):
        r = requests.get(url, headers=HEADERS, params=params, timeout=30)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 403 and "rate limit" in r.text.lower():
            wait = int(r.headers.get("Retry-After", 60))
            log.warning("Rate limited — sleeping %ds", wait)
            time.sleep(wait)
        else:
            log.error("HTTP %s for %s", r.status_code, url)
            return {}
    return {}


def raw_get(url: str) -> str:
    """GET a raw.githubusercontent URL."""
    for attempt in range(3):
        r = requests.get(url, timeout=30)
        if r.status_code == 200:
            return r.text
        time.sleep(2)
    log.warning("Could not fetch %s", url)
    return ""


def get_judging_repos() -> list[dict]:
    """Return all *-judging repos in the sherlock-audit org."""
    repos, page = [], 1
    while True:
        data = gh_get(
            f"https://api.github.com/orgs/{ORG}/repos",
            params={"type": "public", "per_page": 100, "page": page},
        )
        if not data:
            break
        batch = [r for r in data if r["name"].endswith("-judging")]
        repos.extend(batch)
        log.info("Page %d — %d judging repos so far", page, len(repos))
        if len(data) < 100:
            break
        page += 1
        time.sleep(SLEEP_BETWEEN)
    return repos


# ── finding parser ─────────────────────────────────────────────────────────────

SEVERITY_RE = re.compile(r"#\s+Issue\s+(H|M|L|I|G)-(\d+)[:：]?\s*(.*)", re.IGNORECASE)
SEVERITY_MAP = {
    "H": "High",
    "M": "Medium",
    "L": "Low",
    "I": "Informational",
    "G": "Gas",
}

FOUND_BY_RE = re.compile(r"##\s+Found by\s*\n(.*?)(?=\n##|\Z)", re.DOTALL)
SUMMARY_RE = re.compile(r"##\s+Summary\s*\n(.*?)(?=\n##|\Z)", re.DOTALL)
DETAIL_RE = re.compile(r"##\s+Vulnerability Detail\s*\n(.*?)(?=\n##|\Z)", re.DOTALL)
IMPACT_RE = re.compile(r"##\s+Impact\s*\n(.*?)(?=\n##|\Z)", re.DOTALL)
RECOMMEND_RE = re.compile(r"##\s+Recommendation\s*\n(.*?)(?=\n##|\Z)", re.DOTALL)
SOURCE_RE = re.compile(r"Source:\s*(https?://\S+)")


def parse_findings(markdown: str, repo_name: str) -> list[dict]:
    """
    Split a Sherlock README.md into individual findings.
    Each finding block starts with  '# Issue H-N:' or '# Issue M-N:' etc.
    """
    # Split on issue headers while keeping the header in each chunk
    parts = re.split(r"(?=# Issue [HMLIGhmlg]-\d+)", markdown)

    findings = []
    for part in parts:
        m = SEVERITY_RE.match(part.strip())
        if not m:
            continue

        severity_code, issue_num, title = (
            m.group(1).upper(),
            m.group(2),
            m.group(3).strip(),
        )

        def extract(pattern):
            hit = pattern.search(part)
            return hit.group(1).strip() if hit else ""

        source_match = SOURCE_RE.search(part)
        findings.append(
            {
                "source": "sherlock",
                "contest": repo_name.replace("-judging", ""),
                "issue_id": f"{severity_code}-{issue_num}",
                "severity": SEVERITY_MAP.get(severity_code, severity_code),
                "title": title,
                "found_by": extract(FOUND_BY_RE),
                "summary": extract(SUMMARY_RE),
                "detail": extract(DETAIL_RE),
                "impact": extract(IMPACT_RE),
                "recommendation": extract(RECOMMEND_RE),
                "source_url": source_match.group(1) if source_match else "",
                "raw": part.strip(),
            }
        )
    return findings


# ── main ───────────────────────────────────────────────────────────────────────


def scrape_repo(repo: dict) -> list[dict]:
    name = repo["name"]
    branch = repo.get("default_branch", "main")
    url = f"https://raw.githubusercontent.com/{ORG}/{name}/{branch}/README.md"

    log.info("Fetching %s", url)
    md = raw_get(url)
    if not md:
        return []

    findings = parse_findings(md, name)
    log.info("  → %d findings", len(findings))

    # save raw markdown
    (OUTPUT_DIR / f"{name}.md").write_text(md, encoding="utf-8")
    return findings


def main():
    log.info("Fetching repo list for org: %s", ORG)
    repos = get_judging_repos()
    log.info("Total judging repos: %d", len(repos))

    if MAX_REPOS:
        repos = repos[:MAX_REPOS]

    all_findings: list[dict] = []
    for i, repo in enumerate(repos, 1):
        findings = scrape_repo(repo)
        all_findings.extend(findings)
        log.info("[%d/%d] cumulative findings: %d", i, len(repos), len(all_findings))
        time.sleep(SLEEP_BETWEEN)

    out_path = OUTPUT_DIR / "all_findings.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for finding in all_findings:
            f.write(json.dumps(finding) + "\n")

    log.info("Done — %d findings saved to %s", len(all_findings), out_path)

    # quick severity breakdown
    from collections import Counter

    counts = Counter(f["severity"] for f in all_findings)
    for sev, n in sorted(counts.items()):
        log.info("  %-15s %d", sev, n)


if __name__ == "__main__":
    main()
