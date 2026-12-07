# VeriAudit backend: FastAPI + Slither + solc + embedding model.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    SOLC_VERSION=0.8.24

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-only torch first, so sentence-transformers does not pull ~2 GB of CUDA wheels.
RUN pip install uv \
    && uv pip install --system torch --index-url https://download.pytorch.org/whl/cpu

COPY pyproject.toml ./
RUN uv pip install --system -r pyproject.toml

# Compiler for Slither and the AST step. Contracts with other pragmas still get
# the LLM + RAG audit; Slither/AST report an error for them instead of failing.
RUN solc-select install ${SOLC_VERSION} && solc-select use ${SOLC_VERSION}

# Bake the embedding model into the image (no download on the first request).
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"

COPY . .

RUN useradd --create-home --uid 10001 veriaudit \
    && mkdir -p /app/logs /app/contracts /app/results \
    && chown -R veriaudit /app /opt/hf \
    && cp -r /root/.solc-select /home/veriaudit/.solc-select \
    && chown -R veriaudit /home/veriaudit/.solc-select
USER veriaudit

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
