"""Check that production retrieval (pgvector + BM25 in rag/pipeline/similarity.py)
returns the same top 5 as the offline eval index for the production config.

    python -m evals.prod_parity          # needs DATABASE_URL; read-only

Production searches the whole corpus, while the eval removes each case's own
contest. So parity is checked with the eval's contest filter off.
"""

import json

import numpy as np
from dotenv import load_dotenv

load_dotenv()

from evals.configs import CONFIGS, PRODUCTION  # noqa: E402
from evals.index import Index, load_rows, query_text_for  # noqa: E402
from evals.run_eval import load_cases  # noqa: E402
from rag.pipeline.embedding import embed_text  # noqa: E402
from rag.pipeline.similarity import search_similar  # noqa: E402


def main(n: int = 10) -> None:
    cfg = CONFIGS[PRODUCTION]
    index = Index(load_rows())
    mask = index.member_mask(cfg)
    same, overlap = 0, []
    for case in load_cases("dev")[:n]:
        q = query_text_for(case, cfg)
        prod = [r["chunk_id"] for r in search_similar(embed_text(q), top_k=5, query_text=q)]
        qv = np.array(embed_text(q), dtype=np.float32)
        offline = [index.rows[i]["chunk_id"] for i in index.search(qv, q, cfg, mask, top_k=5)]
        same += prod == offline
        overlap.append(len(set(prod) & set(offline)) / 5)
        if prod != offline:
            print("differs:", case["id"], "\n  prod   ", prod, "\n  offline", offline)
    result = {"cases": n, "identical_top5": same, "mean_overlap@5": round(sum(overlap) / n, 3)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
