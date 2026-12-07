-- Schema for the RAG index. Matches the live table (read from information_schema
-- on 2026-12-07): bge-small-en-v1.5 embeddings (384 dims), HNSW cosine index.
-- Loaded automatically by docker-compose on first start of the db volume.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS audit_findings (
    id          BIGSERIAL PRIMARY KEY,
    chunk_id    TEXT NOT NULL UNIQUE,   -- source:contest:issue_id (see rag/preprocessing/chunk_reports.py)
    source      TEXT NOT NULL,
    contest     TEXT,
    issue_id    TEXT,
    title       TEXT,
    severity    TEXT,
    content     TEXT NOT NULL,          -- full chunk text, shown to users and the LLM
    source_url  TEXT,
    embedding   vector(384)             -- embedding of the title_desc view
);

CREATE INDEX IF NOT EXISTS audit_embedding_idx
    ON audit_findings USING hnsw (embedding vector_cosine_ops);
