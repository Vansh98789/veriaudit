import psycopg
import os


def search_similar(query_embedding, top_k=5):
    conn = psycopg.connect(os.getenv("DATABASE_URL"))
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            chunk_id,
            content,
            title,
            severity,
            source,
            contest,
            issue_id,
            source_url
        FROM audit_findings
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """,
        (query_embedding, top_k),
    )
    rows = cur.fetchall()
    conn.close()
    findings = []
    for row in rows:
        findings.append(
            {
                "chunk_id": row[0],
                "text": row[1],
                "title": row[2],
                "severity": row[3],
                "source": row[4],
                "contest": row[5],
                "issue_id": row[6],
                "source_url": row[7],
            }
        )
    return findings
