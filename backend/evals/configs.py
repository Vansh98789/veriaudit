"""Named retrieval configurations. Each step of tuning adds exactly one lever,
so the changelog can attribute every change in score to a single cause."""

from evals.index import RetrievalConfig

NOISE = ("Gas", "QA", "")

CONFIGS = {
    # What is deployed today: colliding chunk ids, legacy text formats.
    "baseline": RetrievalConfig(name="baseline"),
    # Lever 1: unique chunk ids -> all 7,304 documents are actually indexed.
    "fix_ids": RetrievalConfig(name="fix_ids", id_mode="unique"),
    # Lever 2: do not retrieve Gas/QA/unlabelled reports for security findings.
    "filter_noise": RetrievalConfig(name="filter_noise", id_mode="unique", exclude_severities=NOISE),
    # Lever 3: embed title + cleaned description (no PoC code/URLs, no boilerplate labels).
    "clean_views": RetrievalConfig(
        name="clean_views",
        id_mode="unique",
        exclude_severities=NOISE,
        doc_view="title_desc",
        query_view="title_desc",
    ),
    # Lever 4: add BM25 and fuse with reciprocal rank fusion.
    "hybrid": RetrievalConfig(
        name="hybrid",
        id_mode="unique",
        exclude_severities=NOISE,
        doc_view="title_desc",
        query_view="title_desc",
        hybrid=True,
    ),
    # Lever 5: query with the finding title only. Long LLM-written descriptions
    # pulled results toward the subject (fees, pools) instead of the bug class.
    "title_query": RetrievalConfig(
        name="title_query",
        id_mode="unique",
        exclude_severities=NOISE,
        doc_view="title_desc",
        query_view="title",
        hybrid=True,
    ),
}

# Selected on dev by MRR@10 (declared before the test run). See docs/eval/05-run-and-tune.md.
PRODUCTION = "title_query"
