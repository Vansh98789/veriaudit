from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from src.security import Security, SlidingWindowLimiter


def _app(monkeypatch, api_key=None, limit="3"):
    if api_key:
        monkeypatch.setenv("VERIAUDIT_API_KEY", api_key)
    else:
        monkeypatch.delenv("VERIAUDIT_API_KEY", raising=False)
    monkeypatch.setenv("VERIAUDIT_RATE_LIMIT_PER_MIN", limit)
    app = FastAPI()
    sec = Security()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        return sec(request) or await call_next(request)

    app.add_middleware(CORSMiddleware, allow_origins=["http://ui.test"], allow_methods=["*"], allow_headers=["*"])

    @app.post("/audit")
    def audit():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"ok": True}

    return TestClient(app)


def test_limiter_window():
    lim = SlidingWindowLimiter(limit=2, window_s=60)
    assert lim.check("a", now=0) == 0 and lim.check("a", now=1) == 0
    assert lim.check("a", now=2) > 0  # third hit inside the window
    assert lim.check("b", now=2) == 0  # other clients unaffected
    assert lim.check("a", now=61) == 0  # first hit expired


def test_rate_limit_returns_429_with_cors(monkeypatch):
    client = _app(monkeypatch, limit="2")
    h = {"Origin": "http://ui.test"}
    assert [client.post("/audit", headers=h).status_code for _ in range(2)] == [200, 200]
    r = client.post("/audit", headers=h)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    # CORS is outermost, so the browser can read the 429.
    assert r.headers.get("access-control-allow-origin") == "http://ui.test"
    assert client.get("/health").status_code == 200  # public path is never limited


def test_api_key_required_when_configured(monkeypatch):
    client = _app(monkeypatch, api_key="s3cret-key", limit="50")
    assert client.post("/audit").status_code == 401
    assert client.post("/audit", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/audit", headers={"X-API-Key": "s3cret-key"}).status_code == 200
    assert client.get("/health").status_code == 200
