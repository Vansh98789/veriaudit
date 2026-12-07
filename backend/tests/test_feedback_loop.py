"""End-to-end: traced request -> thumbs-down -> candidate -> approved -> regression set."""

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

import evals.feedback as fb
from src.observability import tracing
from src.routes import feedback as route


def test_thumbs_down_becomes_regression_case(tmp_path, monkeypatch):
    monkeypatch.setattr(tracing, "TRACE_FILE", tmp_path / "traces.jsonl")
    monkeypatch.setattr(route, "FEEDBACK_FILE", tmp_path / "feedback.jsonl")
    monkeypatch.setattr(fb, "FEEDBACK_FILE", tmp_path / "feedback.jsonl")
    monkeypatch.setattr(fb, "CANDIDATES", tmp_path / "candidates.jsonl")
    monkeypatch.setattr(fb, "REGRESSION", tmp_path / "regression.jsonl")

    # 1. A traced audit request that retrieved precedents for finding F-01.
    t = tracing.start_trace("POST /audit")
    with tracing.span("rag.finding", finding_id="F-01") as s:
        s["attrs"].update(
            finding={"title": "Reentrancy in withdraw()", "description": "external call before state update"},
            retrieved=["code4rena:x:1", "code4rena:x:2"],
        )
    tracing.end_trace()

    # 2. The user gives a thumbs-down through the API.
    app = FastAPI()
    app.include_router(route.router)
    r = TestClient(app).post(
        "/feedback",
        json={"trace_id": t["trace_id"], "finding_id": "F-01", "rating": "down", "reason": "irrelevant_precedent"},
    )
    assert r.status_code == 200
    bad = TestClient(app).post("/feedback", json={"trace_id": "x; rm -rf", "finding_id": "F", "rating": "down"})
    assert bad.status_code == 422  # trace ids are validated at the boundary

    # 3. promote -> candidate with the rejected precedents attached.
    fb.promote()
    cands = fb._read(fb.CANDIDATES)
    assert len(cands) == 1
    assert cands[0]["category"] == "reentrancy"
    assert cands[0]["rejected_chunk_ids"] == ["code4rena:x:1", "code4rena:x:2"]
    fb.promote()  # idempotent
    assert len(fb._read(fb.CANDIDATES)) == 1

    # 4. A reviewer approves it; accept -> regression set.
    cands[0]["approved"] = True
    (tmp_path / "candidates.jsonl").write_text(json.dumps(cands[0]) + "\n", encoding="utf-8")
    fb.accept()
    reg = fb._read(fb.REGRESSION)
    assert [c["id"] for c in reg] == [cands[0]["id"]]
    assert fb._read(fb.CANDIDATES) == []
