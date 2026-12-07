"""Production retrieval. Mirrors the `title_query` eval config
(backend/evals/configs.py): unique chunk ids, Gas/QA/unlabelled reports
excluded, title+description document view, title-only query, dense + BM25
fused with reciprocal rank fusion (shared code in rag/pipeline/lexical.py).
"""

import json
import os
import threading
from pathlib import Path

import numpy as np
import psycopg

from rag.pipeline.lexical import BM25, rrf, tokens
from rag.pipeline.query import build_document_view

EXCLUDED_SEVERITIES = ("Gas", "QA", "")
CANDIDATES = 50
CHUNKS_PATH = Path(__file__).resolve().parents[1] / "data" / "processed" / "chunks.jsonl"

_lex_lock = threading.Lock()
_lex: dict | None = None


def _lexical_index() -> dict:
    """BM25 over the same documents and view as the vector index, built once per process."""
    global _lex
    with _lex_lock:
        if _lex is None:
            ids, docs = [], []
            with open(CHUNKS_PATH, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    c = json.loads(line)
                    if (c["metadata"].get("severity") or "") in EXCLUDED_SEVERITIES:
                        continue
                    ids.append(c["chunk_id"])
                    docs.append(tokens(build_document_view(c["text"], c["metadata"].get("title") or "", "title_desc")))
            _lex = {"ids": ids, "bm25": BM25(docs)}
        return _lex


def _lexical_ranking(query_text: str, k: int) -> list[str]:
    idx = _lexical_index()
    scores = idx["bm25"].scores(tokens(query_text))
    order = np.argsort(-scores)[:k]
    return [idx["ids"][i] for i in order if scores[i] > 0]


_COLUMNS = "chunk_id, content, title, severity, source, contest, issue_id, source_url"


def _row_to_dict(row) -> dict:
    keys = ["chunk_id", "text", "title", "severity", "source", "contest", "issue_id", "source_url"]
    return dict(zip(keys, row))


# pgvector's HNSW default ef_search is 40, which caps results below CANDIDATES (50)
# and makes the candidate set approximate. 200 keeps the top 50 close to exact,
# so production matches the evaluated ranking (python -m evals.prod_parity).
HNSW_EF_SEARCH = 200
# At 7,304 rows an exact scan is cheap; it removes approximate-search differences.
EXACT_SEARCH = os.getenv("VERIAUDIT_EXACT_SEARCH", "1") == "1"


def search_similar(query_embedding, top_k=5, query_text: str | None = None):
    with psycopg.connect(os.getenv("DATABASE_URL")) as conn, conn.cursor() as cur:
        cur.execute(f"SET LOCAL hnsw.ef_search = {int(HNSW_EF_SEARCH)}")
        if EXACT_SEARCH:
            cur.execute("SET LOCAL enable_indexscan = off")
        cur.execute(
            f"""
            SELECT {_COLUMNS}
            FROM audit_findings
            WHERE COALESCE(severity, '') <> ALL(%s)
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (list(EXCLUDED_SEVERITIES), query_embedding, CANDIDATES if query_text else top_k),
        )
        dense = {r[0]: _row_to_dict(r) for r in cur.fetchall()}
        if not query_text:
            return list(dense.values())[:top_k]

        lexical = _lexical_ranking(query_text, CANDIDATES)
        fused = rrf([list(dense), lexical], top_k=top_k)
        missing = [cid for cid in fused if cid not in dense]
        if missing:
            cur.execute(f"SELECT {_COLUMNS} FROM audit_findings WHERE chunk_id = ANY(%s)", (missing,))
            dense.update({r[0]: _row_to_dict(r) for r in cur.fetchall()})
    return [dense[cid] for cid in fused if cid in dense]
