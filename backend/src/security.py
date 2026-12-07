"""API key check and per-client rate limiting.

API key (optional)
    If VERIAUDIT_API_KEY is set, every request except /health and the docs must
    send it in the `X-API-Key` header. Compared in constant time. A key shipped
    inside a browser bundle is visible to anyone who loads the page, so for a
    public demo put the key in a server-side proxy, or rely on the rate limit.

Rate limit
    Sliding window per client (API key if sent, else client IP). LLM-backed
    routes are the expensive ones; each audit costs model tokens. In-memory and
    per-process: behind several workers or replicas, move it to Redis.
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

PUBLIC_PATHS = {"/health", "/health/db", "/docs", "/redoc", "/openapi.json"}
EXPENSIVE_PATHS = {"/audit", "/llm-analysis", "/fix-code", "/poc", "/version"}


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit = limit
        self.window_s = window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, now: float | None = None) -> float:
        """Record a hit. Return 0 if allowed, otherwise seconds until the next slot frees."""
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return max(0.0, q[0] + self.window_s - now)
            q.append(now)
            return 0.0


class Security:
    def __init__(self):
        self.api_key = os.getenv("VERIAUDIT_API_KEY") or None
        self.expensive = SlidingWindowLimiter(_int_env("VERIAUDIT_RATE_LIMIT_PER_MIN", 10))
        self.default = SlidingWindowLimiter(_int_env("VERIAUDIT_RATE_LIMIT_DEFAULT_PER_MIN", 60))

    @staticmethod
    def client_id(request: Request) -> str:
        key = request.headers.get("x-api-key")
        if key:
            return "key:" + key[-8:]
        return "ip:" + (request.client.host if request.client else "unknown")

    def __call__(self, request: Request) -> JSONResponse | None:
        """Return an error response to short-circuit the request, or None to continue."""
        path = request.url.path
        if request.method == "OPTIONS" or path in PUBLIC_PATHS:
            return None
        if self.api_key:
            sent = request.headers.get("x-api-key", "")
            if not hmac.compare_digest(sent.encode(), self.api_key.encode()):
                return JSONResponse(status_code=401, content={"success": False, "error": "missing or invalid API key"})
        limiter = self.expensive if path in EXPENSIVE_PATHS else self.default
        wait = limiter.check(f"{self.client_id(request)}|{path in EXPENSIVE_PATHS}")
        if wait:
            return JSONResponse(
                status_code=429,
                content={"success": False, "error": "rate limit exceeded"},
                headers={"Retry-After": str(int(wait) + 1)},
            )
        return None
