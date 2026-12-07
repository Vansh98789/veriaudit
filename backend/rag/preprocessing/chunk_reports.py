import hashlib
import json
from pathlib import Path

INPUT_FILE = Path("rag/data/processed/normalized_reports.jsonl")

OUTPUT_FILE = Path("rag/data/processed/chunks.jsonl")


def make_chunk_id(report, text):
    """Globally unique id: source:contest:issue_id[:content-hash].

    The old id (`source_issue_id`) collided across contests, so the
    `ON CONFLICT (chunk_id) DO NOTHING` insert silently dropped ~94% of rows.
    A short content hash is appended only when issue_id is missing/ambiguous.
    """
    source = report.get("source") or "unknown"
    contest = report.get("contest") or "unknown"
    issue_id = report.get("issue_id") or ""
    base = f"{source}:{contest}:{issue_id}"
    if not issue_id:
        base += ":" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return base


def build_chunk(report):

    title = report.get("title", "")
    severity = report.get("severity", "")
    description = report.get("description", "")
    recommendation = report.get("recommendation", "")
    poc = report.get("proof_of_concept", "")

    text = f"""
Title: {title}

Severity: {severity}

Description:
{description}

Proof of Concept:
{poc}

Recommendation:
{recommendation}
""".strip()

    return {
        "chunk_id": make_chunk_id(report, text),
        "text": text,
        "metadata": {
            "source": report.get("source"),
            "contest": report.get("contest"),
            "issue_id": report.get("issue_id"),
            "severity": report.get("severity"),
            "title": report.get("title"),
            "source_url": report.get("source_url"),
        },
    }


def main():

    chunks = []

    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue

            report = json.loads(line)

            chunks.append(build_chunk(report))

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(chunk) + "\n")

    print(f"Created {len(chunks)} chunks")
    print(f"Saved to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
