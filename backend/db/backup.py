"""Back up or restore the audit_findings table (including embeddings) as JSON lines.

    python db/backup.py backup                 # -> db/backups/audit_findings_<UTC>.jsonl
    python db/backup.py restore <file>         # DELETE all rows, then load the file

Run `backup` before `rag/embeddings/embed_and_store.py --reset`.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()
COLS = ["chunk_id", "source", "contest", "issue_id", "title", "severity", "content", "source_url"]
BACKUP_DIR = Path(__file__).resolve().parent / "backups"


def backup() -> Path:
    BACKUP_DIR.mkdir(exist_ok=True)
    path = BACKUP_DIR / f"audit_findings_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.jsonl"
    n = 0
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur, open(path, "w", encoding="utf-8") as f:
        cur.execute(f"SELECT {', '.join(COLS)}, embedding::text FROM audit_findings ORDER BY id")
        for row in cur:
            f.write(json.dumps({**dict(zip(COLS, row[:-1])), "embedding": row[-1]}) + "\n")
            n += 1
    print(f"backed up {n} rows to {path}")
    return path


def restore(path: str) -> None:
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM audit_findings")
        cur.executemany(
            f"INSERT INTO audit_findings ({', '.join(COLS)}, embedding) VALUES ({', '.join(['%s'] * len(COLS))}, %s::vector)",
            [tuple(r[c] for c in COLS) + (r["embedding"],) for r in rows],
        )
        conn.commit()
        cur.execute("SELECT count(*) FROM audit_findings")
        print(f"restored {cur.fetchone()[0]} rows from {path}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["backup"]:
        backup()
    elif sys.argv[1:2] == ["restore"] and len(sys.argv) == 3:
        restore(sys.argv[2])
    else:
        sys.exit(__doc__)
