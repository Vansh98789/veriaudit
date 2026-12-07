from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
EVALS = BACKEND / "evals"
CHUNKS_PATH = BACKEND / "rag" / "data" / "processed" / "chunks.jsonl"
DATASETS = EVALS / "datasets"
CACHE_DIR = EVALS / ".cache"
RUNS_DIR = EVALS / "runs"
DOCS_EVAL = BACKEND.parent / "docs" / "eval"

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
DEV_PATH = DATASETS / "retrieval_dev.jsonl"
TEST_PATH = DATASETS / "retrieval_test.jsonl"
MANIFEST_PATH = DATASETS / "MANIFEST.json"
THRESHOLDS_PATH = EVALS / "thresholds.json"
