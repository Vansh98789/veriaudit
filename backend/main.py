import os
import time
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

load_dotenv()

from src.config.database import get_connection  # noqa: E402
from src.observability import langfuse_export  # noqa: E402
from src.observability.tracing import end_trace, start_trace  # noqa: E402
from src.routes.audit import router as audit_router  # noqa: E402
from src.routes.feedback import router as feedback_router  # noqa: E402
from src.routes.fix import router as fix_router  # noqa: E402
from src.routes.poc import router as poc_router  # noqa: E402
from src.routes.rag import router as rag_router  # noqa: E402
from src.routes.version import router as version_compare_route  # noqa: E402
from src.security import Security  # noqa: E402
from src.services.guardrails import SourceRejected  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    langfuse_export.flush()  # send buffered traces before the process exits


app = FastAPI(title="VeriAudit: AI Smart Contract Auditor", lifespan=lifespan)
security = Security()


@app.middleware("http")
async def guard_and_trace(request: Request, call_next):
    denied = security(request)  # API key + rate limit, before any tool or LLM runs
    if denied is not None:
        return denied
    trace = start_trace(f"{request.method} {request.url.path}")
    status = "error"
    try:
        response = await call_next(request)
        status = "ok" if response.status_code < 500 else "error"
        response.headers["X-Trace-Id"] = trace["trace_id"]
        return response
    finally:
        end_trace(status=status)


# Added after the http middleware so CORS is the outermost layer: 401/429
# responses from the guard still carry CORS headers and the browser can read them.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        o.strip()
        for o in os.getenv("VERIAUDIT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id", "Retry-After"],
)


@app.exception_handler(SourceRejected)
async def source_rejected(_: Request, exc: SourceRejected):
    return JSONResponse(status_code=422, content={"success": False, "error": str(exc)})


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/health/db")
def health_db():
    """Uptime-monitor target: reads one random finding so the database stays warm.

    /health stays DB-free so Render's health check does not restart the API
    during a short database blip.
    """
    started = time.perf_counter()
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT id FROM audit_findings
                WHERE id >= (SELECT floor(random() * (max(id) - min(id) + 1)) + min(id) FROM audit_findings)
                ORDER BY id LIMIT 1
                """
            ).fetchone()
    except Exception:
        return JSONResponse(status_code=503, content={"ok": False, "db": "unavailable"})
    return {"ok": True, "db": "up", "sampled": row is not None, "ms": round((time.perf_counter() - started) * 1000)}


app.include_router(audit_router)
app.include_router(fix_router)
app.include_router(rag_router)
app.include_router(version_compare_route)
app.include_router(poc_router)
app.include_router(feedback_router)
