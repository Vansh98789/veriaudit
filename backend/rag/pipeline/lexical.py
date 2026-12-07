"""BM25 and reciprocal rank fusion, shared by production retrieval and the eval
harness so the hybrid that is measured is the hybrid that is deployed."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import numpy as np

_TOKEN = re.compile(r"[a-z0-9_]{3,}")
_STOP = frozenset("the and for that this with are not can will from have has but its when which into any may all".split())


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_len = np.array([len(d) for d in docs], dtype=np.float32)
        self.avgdl = float(self.doc_len.mean()) if len(docs) else 1.0
        self.tf: dict[str, dict[int, int]] = defaultdict(dict)
        for i, d in enumerate(docs):
            for t, n in Counter(d).items():
                self.tf[t][i] = n
        n_docs = len(docs)
        self.idf = {t: math.log(1 + (n_docs - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.tf.items()}
        self.n = n_docs

    def scores(self, query: list[str]) -> np.ndarray:
        s = np.zeros(self.n, dtype=np.float32)
        for t in set(query):
            postings = self.tf.get(t)
            if not postings:
                continue
            idf = self.idf[t]
            for i, f in postings.items():
                denom = f + self.k1 * (1 - self.b + self.b * self.doc_len[i] / self.avgdl)
                s[i] += idf * f * (self.k1 + 1) / denom
        return s


def rrf(rankings: list[list], k: int = 60, top_k: int = 10) -> list:
    """Reciprocal rank fusion of several ranked id lists."""
    fused: dict = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            fused[item] += 1.0 / (k + rank + 1)
    return [i for i, _ in sorted(fused.items(), key=lambda kv: -kv[1])][:top_k]
