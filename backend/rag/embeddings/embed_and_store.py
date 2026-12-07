"""Embed chunks.jsonl and upsert into Postgres/pgvector.

    python rag/embeddings/embed_and_store.py            # upsert (re-embeds existing rows)
    python rag/embeddings/embed_and_store.py --reset    # delete rows first (drops old colliding ids)
    python rag/embeddings/embed_and_store.py --resume   # continue an interrupted load

Back up first: python db/backup.py backup

Embeds the "title_desc" document view selected by the eval
(docs/eval/05-run-and-tune.md). The full chunk text is still stored in
`content` for display and for the LLM.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rag.pipeline.query import build_document_view  # noqa: E402

load_dotenv()

CHUNK_FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "chunks.jsonl"
DOC_VIEW = "title_desc"
BATCH = 64


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="DELETE all rows before loading")
    ap.add_argument("--resume", action="store_true", help="skip chunk_ids already in the table")
    args = ap.parse_args()

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL not set (see backend/.env.example)")

    chunks = [json.loads(line) for line in open(CHUNK_FILE, encoding="utf-8") if line.strip()]
    ids = [c["chunk_id"] for c in chunks]
    if len(set(ids)) != len(ids):
        raise SystemExit("chunk_id values are not unique; rerun rag/preprocessing/chunk_reports.py")
    total = len(chunks)

    if args.reset:
        with psycopg.connect(database_url) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM audit_findings")
            conn.commit()
            print(f"deleted {cur.rowcount} existing rows")
    if args.resume:
        with psycopg.connect(database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT chunk_id FROM audit_findings")
            have = {r[0] for r in cur.fetchall()}
        chunks = [c for c in chunks if c["chunk_id"] not in have]
        print(f"resume: {len(have)} rows already stored, {len(chunks)} to load")

    model = SentenceTransformer("BAAI/bge-small-en-v1.5")
    done = 0
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start : start + BATCH]
        views = [build_document_view(c["text"], c["metadata"].get("title") or "", DOC_VIEW) for c in batch]
        vecs = model.encode(views, normalize_embeddings=True)
        rows = [
            (
                c["chunk_id"],
                c["metadata"].get("source"),
                c["metadata"].get("contest"),
                c["metadata"].get("issue_id"),
                c["metadata"].get("title"),
                c["metadata"].get("severity"),
                c["text"],
                c["metadata"].get("source_url"),
                "[" + ",".join(map(str, v.tolist())) + "]",
            )
            for c, v in zip(batch, vecs)
        ]
        _upsert_with_retry(database_url, rows)
        done += len(batch)
        print(f"upserted {done}/{len(chunks)}", flush=True)

    with psycopg.connect(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM audit_findings")
        print(f"audit_findings now holds {cur.fetchone()[0]} rows (expected {total})")


UPSERT = """
    INSERT INTO audit_findings
        (chunk_id, source, contest, issue_id, title, severity, content, source_url, embedding)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)
    ON CONFLICT (chunk_id) DO UPDATE SET
        source = EXCLUDED.source, contest = EXCLUDED.contest, issue_id = EXCLUDED.issue_id,
        title = EXCLUDED.title, severity = EXCLUDED.severity, content = EXCLUDED.content,
        source_url = EXCLUDED.source_url, embedding = EXCLUDED.embedding
"""


def _upsert_with_retry(database_url: str, rows: list[tuple], attempts: int = 3) -> None:
    """A short-lived connection per batch: managed Postgres (e.g. Neon) drops
    connections that sit idle while the CPU embeds the next batch."""
    for attempt in range(1, attempts + 1):
        try:
            with psycopg.connect(database_url, connect_timeout=20) as conn, conn.cursor() as cur:
                cur.executemany(UPSERT, rows)
                conn.commit()
            return
        except psycopg.OperationalError as e:
            if attempt == attempts:
                raise
            print(f"connection error ({e.__class__.__name__}); retry {attempt}/{attempts - 1}", flush=True)
            time.sleep(3 * attempt)


if __name__ == "__main__":
    main()
