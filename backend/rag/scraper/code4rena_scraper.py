import os, re, time, json, logging
from pathlib import Path
import requests
from dotenv import load_dotenv


load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger(__name__)

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
ORG = "code-423n4"
OUTPUT_DIR = Path("rag/data/raw/code4rena")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MAX_REPOS = None
SLEEP_BETWEEN = 0.3

SEVERITY_LABELS = {
    "3 (High Risk)": "High",
    "2 (Medium Risk)": "Medium",
    "1 (Low Risk)": "Low",
    "QA (Quality Assurance)": "QA",
    "G (Gas Optimization)": "Gas",
}

HEADERS = {"Accept": "application/vnd.github+json"}
if GITHUB_TOKEN:
    HEADERS["Authorization"] = f"Bearer {GITHUB_TOKEN}"
else:
    log.warning(
        "No GITHUB_TOKEN set — unauthenticated limit is 60 req/hr. "
        "Set GITHUB_TOKEN for 5000 req/hr."
    )


def gh_get(url: str, params: dict | None = None):

    for attempt in range(5):
        r = requests.get(url, headers=HEADERS, params=params, timeout=30)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (403, 429):
            wait = int(r.headers.get("Retry-After", 90))
            log.warning("Rate limited — sleeping %ds (attempt %d)", wait, attempt + 1)
            time.sleep(wait)
        elif r.status_code == 404:
            return []
        else:
            log.error("HTTP %s %s", r.status_code, url)
            time.sleep(5)
    return []


def iter_pages(url: str, params: dict | None = None):
    """Yield all items across paginated GitHub API responses."""
    params = dict(params or {})
    params.setdefault("per_page", 100)
    page = 1
    while True:
        params["page"] = page
        data = gh_get(url, params)
        if not data:
            break
        yield from data
        if len(data) < params["per_page"]:
            break
        page += 1
        time.sleep(SLEEP_BETWEEN)


def get_findings_repos() -> list[dict]:
    """Return all *-findings repos in the code-423n4 org."""
    repos = list(
        iter_pages(
            f"https://api.github.com/orgs/{ORG}/repos",
            params={"type": "public"},
        )
    )
    findings_repos = [r for r in repos if r["name"].endswith("-findings")]
    log.info("Found %d *-findings repos", len(findings_repos))
    return findings_repos


def severity_from_labels(labels: list[dict]) -> str | None:
    for label in labels:
        name = label.get("name", "")
        if name in SEVERITY_LABELS:
            return SEVERITY_LABELS[name]
    return None


def is_duplicate(labels: list[dict]) -> bool:
    return any("duplicate" in l.get("name", "").lower() for l in labels)


def extract_sections(body: str) -> dict:
    """Best-effort extraction of common C4 report sections."""
    if not body:
        return {}

    section_re = re.compile(r"^#{1,3}\s+(.+)$", re.MULTILINE)
    sections: dict[str, str] = {}
    headers = list(section_re.finditer(body))

    for i, match in enumerate(headers):
        title = match.group(1).strip().lower()
        start = match.end()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(body)
        sections[title] = body[start:end].strip()

    return {
        "summary": sections.get("summary") or sections.get("brief/abstract") or "",
        "detail": sections.get("vulnerability detail") or sections.get("details") or "",
        "impact": sections.get("impact") or "",
        "proof_of_concept": sections.get("proof of concept")
        or sections.get("poc")
        or "",
        "recommendation": sections.get("recommended mitigation steps")
        or sections.get("recommendation")
        or sections.get("remediation")
        or "",
    }


def issue_to_finding(issue: dict, repo_name: str) -> dict | None:
    """Convert a GitHub issue to a structured finding dict.  Returns None to skip."""
    labels = issue.get("labels", [])
    severity = severity_from_labels(labels)

    if not severity:
        return None
    if is_duplicate(labels):
        return None

    body = issue.get("body") or ""
    sections = extract_sections(body)

    contest = repo_name.replace("-findings", "")

    return {
        "source": "code4rena",
        "contest": contest,
        "issue_id": str(issue["number"]),
        "severity": severity,
        "title": issue.get("title", "").strip(),
        "labels": [l["name"] for l in labels],
        "summary": sections["summary"],
        "detail": sections["detail"],
        "impact": sections["impact"],
        "proof_of_concept": sections["proof_of_concept"],
        "recommendation": sections["recommendation"],
        "source_url": issue.get("html_url", ""),
        "raw": body,
    }


def scrape_repo(repo: dict) -> list[dict]:
    name = repo["name"]
    api_url = f"https://api.github.com/repos/{ORG}/{name}/issues"

    findings: list[dict] = []
    issue_count = 0

    for issue in iter_pages(api_url, params={"state": "all", "filter": "all"}):
        issue_count += 1
        finding = issue_to_finding(issue, name)
        if finding:
            findings.append(finding)

    log.info("  %s — %d issues → %d findings", name, issue_count, len(findings))

    repo_out = OUTPUT_DIR / f"{name}.jsonl"
    with repo_out.open("w", encoding="utf-8") as f:
        for finding in findings:
            f.write(json.dumps(finding) + "\n")

    return findings


def main():
    repos = get_findings_repos()
    if MAX_REPOS:
        repos = repos[:MAX_REPOS]

    all_findings: list[dict] = []
    for i, repo in enumerate(repos, 1):
        log.info("[%d/%d] scraping %s", i, len(repos), repo["name"])
        findings = scrape_repo(repo)
        all_findings.extend(findings)

    out_path = OUTPUT_DIR / "all_findings.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for finding in all_findings:
            f.write(json.dumps(finding) + "\n")

    log.info(
        "Done — %d confirmed findings across %d contests", len(all_findings), len(repos)
    )

    from collections import Counter

    counts = Counter(f["severity"] for f in all_findings)
    for sev, n in sorted(counts.items()):
        log.info("  %-12s %d", sev, n)


if __name__ == "__main__":
    main()
