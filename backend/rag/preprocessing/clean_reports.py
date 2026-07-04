import json
import re
from pathlib import Path

RAW_DIR = Path("rag/data/raw")
OUTPUT_FILE = Path("rag/data/processed/normalized_reports.jsonl")

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)


def clean_text(text):
    if not text:
        return ""

    text = re.sub(r"\s+", " ", text)
    text = text.replace("\x00", "")
    return text.strip()


def process_code4rena(file_path):
    reports = []

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue

            try:
                item = json.loads(line)

                reports.append(
                    {
                        "source": item.get("source", "code4rena"),
                        "contest": item.get("contest", ""),
                        "issue_id": item.get("issue_id", ""),
                        "severity": item.get("severity", ""),
                        "title": clean_text(item.get("title", "")),
                        "description": clean_text(item.get("impact", "")),
                        "recommendation": clean_text(item.get("recommendation", "")),
                        "proof_of_concept": clean_text(
                            item.get("proof_of_concept", "")
                        ),
                        "source_url": item.get("source_url", ""),
                    }
                )

            except Exception as e:
                print(f"Error in {file_path}: {e}")

    return reports


def process_sherlock(file_path):
    text = file_path.read_text(encoding="utf-8", errors="ignore")

    title = file_path.stem

    return [
        {
            "source": "sherlock",
            "contest": "",
            "issue_id": "",
            "severity": "",
            "title": clean_text(title),
            "description": clean_text(text),
            "recommendation": "",
            "proof_of_concept": "",
            "source_url": "",
        }
    ]


def main():

    all_reports = []

    jsonl_files = list(RAW_DIR.rglob("*.jsonl"))
    md_files = list(RAW_DIR.rglob("*.md"))

    print(f"Found {len(jsonl_files)} jsonl files")
    print(f"Found {len(md_files)} md files")

    for file in jsonl_files:
        print("Processing:", file)
        all_reports.extend(process_code4rena(file))

    for file in md_files:
        print("Processing:", file)
        all_reports.extend(process_sherlock(file))

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for report in all_reports:
            f.write(json.dumps(report) + "\n")

    print(f"Saved {len(all_reports)} reports")


if __name__ == "__main__":
    main()
