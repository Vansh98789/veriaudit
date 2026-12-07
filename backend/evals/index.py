"""In-memory retrieval index that mirrors the production pgvector index.

Production: Postgres + pgvector, cosine distance (`<=>`) over bge-small-en-v1.5
embeddings. Here the same model and the same distance run in numpy, so retrieval
can be evaluated with no database, and tuning levers can be compared quickly.

`id_mode="deployed"` reproduces the live index exactly, including the
`ON CONFLICT (chunk_id) DO NOTHING` behaviour that dropped colliding rows.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from evals.config import CACHE_DIR, CHUNKS_PATH, EMBED_MODEL
from evals.taxonomy import categorize
from rag.pipeline.lexical import BM25, rrf, tokens
from rag.pipeline.query import build_document_view, build_finding_query


@dataclass(frozen=True)
class RetrievalConfig:
    name: str = "baseline"
    id_mode: str = "deployed"  # "deployed" | "unique"
    doc_view: str = "full"  # "full" | "title_desc"
    query_view: str = "full"  # "full" | "title_desc" | "title"
    exclude_severities: tuple = ()  # e.g. ("Gas", "QA", "")
    min_desc_chars: int = 0  # drop stub chunks whose description is shorter than this
    hybrid: bool = False  # dense + BM25 fused with reciprocal rank fusion
    rrf_k: int = 60

    def to_dict(self) -> dict:
        return asdict(self)


def deployed_id(meta: dict) -> str:
    """The chunk_id the old chunker produced (collides across contests)."""
    return f"{meta.get('source') or 'unknown'}_{meta.get('issue_id') or '0'}"


def load_rows(path: Path = CHUNKS_PATH) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            c = json.loads(line)
            m = c["metadata"]
            rows.append(
                {
                    "chunk_id": c["chunk_id"],
                    "deployed_id": deployed_id(m),
                    "contest": m.get("contest") or "",
                    "issue_id": m.get("issue_id") or "",
                    "title": m.get("title") or "",
                    "severity": m.get("severity") or "",
                    "source": m.get("source") or "",
                    "source_url": m.get("source_url") or "",
                    "text": c["text"],
                }
            )
    for r in rows:
        desc = _description_of(r["text"])
        r["category"] = categorize(r["title"], desc, r["severity"])
        r["desc_chars"] = len(desc.strip())
    return rows


def _description_of(text: str) -> str:
    m = re.search(r"Description:\s*(.*?)(?:\n\s*Proof of Concept:|\n\s*Recommendation:|\Z)", text, re.DOTALL)
    return m.group(1) if m else text


_tokens = tokens
_BM25 = BM25

@dataclass
class Index:
    rows: list[dict]
    _emb: dict = field(default_factory=dict)
    _bm25: dict = field(default_factory=dict)
    _model: object = None

    # -- model / embeddings -------------------------------------------------
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(EMBED_MODEL)
        return self._model

    def _fingerprint(self) -> str:
        h = hashlib.sha1()
        for r in self.rows:
            h.update(r["chunk_id"].encode())
            h.update(str(len(r["text"])).encode())
        return h.hexdigest()[:12]

    def doc_texts(self, view: str) -> list[str]:
        return [build_document_view(r["text"], r["title"], view) for r in self.rows]

    def embeddings(self, view: str) -> np.ndarray:
        if view in self._emb:
            return self._emb[view]
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = CACHE_DIR / f"emb_{EMBED_MODEL.split('/')[-1]}_{view}_{self._fingerprint()}.npy"
        if path.exists():
            arr = np.load(path)
        else:
            # Embed in shards saved to disk so an interrupted run resumes instead of restarting.
            texts = self.doc_texts(view)
            shard_dir = CACHE_DIR / (path.stem + "_shards")
            shard_dir.mkdir(exist_ok=True)
            size = 512
            parts = []
            for start in range(0, len(texts), size):
                sp = shard_dir / f"{start:06d}.npy"
                if not sp.exists():
                    vecs = (
                        self.model()
                        .encode(texts[start : start + size], batch_size=32, normalize_embeddings=True)
                        .astype(np.float32)
                    )
                    np.save(sp, vecs)
                    print(f"[index] view={view} embedded {min(start + size, len(texts))}/{len(texts)}", flush=True)
                parts.append(np.load(sp))
            arr = np.concatenate(parts)
            np.save(path, arr)
        self._emb[view] = arr
        return arr

    def embed_queries(self, queries: list[str]) -> np.ndarray:
        return self.model().encode(queries, batch_size=64, normalize_embeddings=True).astype(np.float32)

    def bm25(self, view: str) -> _BM25:
        if view not in self._bm25:
            self._bm25[view] = _BM25([_tokens(t) for t in self.doc_texts(view)])
        return self._bm25[view]

    # -- membership ---------------------------------------------------------
    def member_mask(self, cfg: RetrievalConfig) -> np.ndarray:
        """Rows that exist in the index under this config."""
        mask = np.zeros(len(self.rows), dtype=bool)
        seen = set()
        for i, r in enumerate(self.rows):
            if cfg.id_mode == "deployed":
                if r["deployed_id"] in seen:  # ON CONFLICT DO NOTHING keeps the first row
                    continue
                seen.add(r["deployed_id"])
            if r["severity"] in cfg.exclude_severities:
                continue
            if r["desc_chars"] < cfg.min_desc_chars:
                continue
            mask[i] = True
        return mask

    # -- search -------------------------------------------------------------
    def search(
        self,
        query_vec: np.ndarray,
        query_text: str,
        cfg: RetrievalConfig,
        mask: np.ndarray,
        top_k: int = 10,
        exclude_contest: str | None = None,
    ) -> list[int]:
        allowed = mask.copy()
        if exclude_contest:
            allowed &= np.array([r["contest"] != exclude_contest for r in self.rows])
        dense = self.embeddings(cfg.doc_view) @ query_vec
        dense = np.where(allowed, dense, -np.inf)
        dense_rank = np.argsort(-dense)[: max(top_k, 50)]
        dense_rank = [int(i) for i in dense_rank if allowed[i]]
        if not cfg.hybrid:
            return dense_rank[:top_k]
        lex = self.bm25(cfg.doc_view).scores(_tokens(query_text))
        lex = np.where(allowed, lex, -np.inf)
        lex_rank = [int(i) for i in np.argsort(-lex)[:50] if allowed[i] and lex[i] > 0]
        return rrf([dense_rank, lex_rank], k=cfg.rrf_k, top_k=top_k)


def query_text_for(case: dict, cfg: RetrievalConfig) -> str:
    return build_finding_query(case["finding"], cfg.query_view)
