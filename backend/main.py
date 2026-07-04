from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.routes.audit import router as audit_router
from src.routes.fix import router as fix_router
from src.routes.rag import router as rag_router
from src.routes.version import router as version_compare_route
from src.routes.poc import router as poc_router

app = FastAPI(title="AI Smart Contract Auditor")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(audit_router)
app.include_router(fix_router)
app.include_router(rag_router)
app.include_router(version_compare_route)
app.include_router(poc_router)
