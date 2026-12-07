import json
from types import SimpleNamespace

import pytest

from src.observability import tracing
from src.observability.monitor import summarise


@pytest.fixture
def trace_file(tmp_path, monkeypatch):
    path = tmp_path / "traces.jsonl"
    monkeypatch.setattr(tracing, "TRACE_FILE", path)
    return path


def test_spans_nest_and_tokens_sum(trace_file):
    tracing.start_trace("POST /audit")
    with tracing.span("rag"):
        with tracing.span("rag.llm"):
            tracing.record_llm_usage(
                SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20)), "m"
            )
    t = tracing.end_trace()
    names = {s["name"]: s for s in t["spans"]}
    assert names["rag.llm"]["parent"] == names["rag"]["span_id"]
    assert t["tokens"] == {"prompt": 100, "completion": 20, "total": 120}
    assert json.loads(trace_file.read_text().splitlines()[0])["trace_id"] == t["trace_id"]


def test_span_records_errors(trace_file):
    tracing.start_trace("x")
    with pytest.raises(ValueError):
        with tracing.span("boom"):
            raise ValueError("bad")
    t = tracing.end_trace(status="error")
    assert t["spans"][0]["status"] == "error" and "ValueError" in t["spans"][0]["error"]
    assert summarise([t])["spans"]["boom"]["errors"] == 1


def test_span_is_noop_without_trace():
    with tracing.span("free") as s:
        assert s == {}
