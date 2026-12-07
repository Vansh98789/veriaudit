"""Dev-only sweep over retrieval variants. Never touches the test split.

    python -m evals.sweep
"""

from evals.index import Index, RetrievalConfig, load_rows
from evals.run_eval import evaluate, load_cases

N = ("Gas", "QA", "")
U = {"id_mode": "unique", "exclude_severities": N}
CV = {"doc_view": "title_desc", "query_view": "title_desc"}
CVT = {"doc_view": "title_desc", "query_view": "title"}

VARIANTS = {
    "filter_noise": RetrievalConfig(**U),
    "fn+hybrid": RetrievalConfig(**U, hybrid=True),
    "fn+stub80": RetrievalConfig(**U, min_desc_chars=80),
    "fn+stub80+hybrid": RetrievalConfig(**U, min_desc_chars=80, hybrid=True),
    "cv": RetrievalConfig(**U, **CV),
    "cv+hybrid": RetrievalConfig(**U, **CV, hybrid=True),
    "cv+stub80+hybrid": RetrievalConfig(**U, **CV, min_desc_chars=80, hybrid=True),
    "cv-qtitle": RetrievalConfig(**U, **CVT),
    "cv-qtitle+hybrid": RetrievalConfig(**U, **CVT, hybrid=True),
    "cv-qtitle+stub80+hybrid": RetrievalConfig(**U, **CVT, min_desc_chars=80, hybrid=True),
}


def main() -> None:
    index = Index(load_rows())
    cases = load_cases("dev")
    print(f"{'variant':26s} {'hit@1':>6s} {'hit@3':>6s} {'hit@5':>6s} {'mrr':>6s} {'p@5':>6s}")
    for name, cfg in VARIANTS.items():
        m = evaluate(index, cfg, cases)["metrics"]
        print(
            f"{name:26s} {m['hit@1']:6.2f} {m['hit@3']:6.2f} {m['hit@5']:6.2f} {m['mrr@10']:6.3f} {m['precision@5']:6.2f}",
            flush=True,
        )


if __name__ == "__main__":
    main()
