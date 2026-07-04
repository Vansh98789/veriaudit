import json
import os
from dotenv import load_dotenv

import psycopg
from sentence_transformers import SentenceTransformer

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
CHUNK_FILE = "rag/data/processed/chunks.jsonl"

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not found in .env")

print("Loading embedding model...")
model = SentenceTransformer("BAAI/bge-small-en-v1.5")
print("Model loaded.")

print("Connecting to Neon...")

with psycopg.connect(DATABASE_URL) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT 1")
        print("Database connection successful:", cur.fetchone())

        count = 0

        with open(CHUNK_FILE, "r", encoding="utf-8") as f:
            for line in f:
                chunk = json.loads(line)

                text = chunk["text"]
                metadata = chunk["metadata"]

                print(f"Embedding {chunk['chunk_id']}...")

                embedding = model.encode(text, normalize_embeddings=True).tolist()

                # pgvector format
                embedding_str = "[" + ",".join(map(str, embedding)) + "]"

                print(f"Inserting {chunk['chunk_id']} (dim={len(embedding)})")

                cur.execute(
                    """
                    INSERT INTO audit_findings (
                        chunk_id,
                        source,
                        contest,
                        issue_id,
                        title,
                        severity,
                        content,
                        source_url,
                        embedding
                    )
                    VALUES (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s
                    )
                    ON CONFLICT (chunk_id)
                    DO NOTHING
                    """,
                    (
                        chunk["chunk_id"],
                        metadata.get("source"),
                        metadata.get("contest"),
                        metadata.get("issue_id"),
                        metadata.get("title"),
                        metadata.get("severity"),
                        text,
                        metadata.get("source_url"),
                        embedding_str,
                    ),
                )

                count += 1

                if count % 100 == 0:
                    conn.commit()
                    print(f"Committed {count} records")

        conn.commit()

print(f"Finished. Stored {count} records.")
