"""Summarise traces: request latency, per-span p50/p95, token usage, error rate.

python -m src.observability.monitor            # last 500 traces
python -m src.observability.monitor --trace <trace_id>
"""

from __future__ import annotations

import argparse
from collections import defaultdict

from src.observability.tracing import read_traces


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(round(p / 100 * (len(v) - 1)))))
    return v[k]


def summarise(traces: list[dict]) -> dict:
    by_route: dict[str, list[dict]] = defaultdict(list)
    spans: dict[str, list[float]] = defaultdict(list)
    span_err: dict[str, int] = defaultdict(int)
    for t in traces:
        by_route[t["name"]].append(t)
        for s in t["spans"]:
            if s["name"] == "llm.usage":
                continue
            spans[s["name"]].append(s["duration_ms"])
            span_err[s["name"]] += s["status"] != "ok"
    routes = {
        r: {
            "requests": len(ts),
            "errors": sum(t["status"] != "ok" for t in ts),
            "p50_ms": pct([t["duration_ms"] for t in ts], 50),
            "p95_ms": pct([t["duration_ms"] for t in ts], 95),
            "avg_tokens": round(sum(t["tokens"]["total"] for t in ts) / len(ts), 1),
        }
        for r, ts in by_route.items()
    }
    span_stats = {
        n: {"count": len(v), "errors": span_err[n], "p50_ms": pct(v, 50), "p95_ms": pct(v, 95)}
        for n, v in spans.items()
    }
    return {"routes": routes, "spans": span_stats}


def print_trace(t: dict) -> None:
    print(f"trace {t['trace_id']}  {t['name']}  {t['duration_ms']} ms  status={t['status']}  tokens={t['tokens']}")
    children = defaultdict(list)
    for s in t["spans"]:
        children[s["parent"]].append(s)

    def walk(parent, depth):
        for s in children.get(parent, []):
            tok = f"  tokens={s['tokens']}" if s.get("tokens") else ""
            print(f"{'  ' * depth}- {s['name']:28s} {s['duration_ms']:>9.1f} ms  {s['status']}{tok}")
            walk(s["span_id"], depth + 1)

    walk(None, 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--trace")
    args = ap.parse_args()
    traces = read_traces(args.limit if not args.trace else None)
    if args.trace:
        for t in traces:
            if t["trace_id"] == args.trace:
                print_trace(t)
                return
        raise SystemExit("trace not found")
    if not traces:
        raise SystemExit("no traces yet; send a request to the API first")
    s = summarise(traces)
    print(f"{'route':24s} {'req':>5s} {'err':>4s} {'p50 ms':>9s} {'p95 ms':>9s} {'avg tok':>8s}")
    for r, v in s["routes"].items():
        print(
            f"{r:24s} {v['requests']:5d} {v['errors']:4d} {v['p50_ms']:9.0f} {v['p95_ms']:9.0f} {v['avg_tokens']:8.0f}"
        )
    print()
    print(f"{'span':28s} {'count':>6s} {'err':>4s} {'p50 ms':>9s} {'p95 ms':>9s}")
    for n, v in sorted(s["spans"].items(), key=lambda kv: -kv[1]["p95_ms"]):
        print(f"{n:28s} {v['count']:6d} {v['errors']:4d} {v['p50_ms']:9.0f} {v['p95_ms']:9.0f}")


if __name__ == "__main__":
    main()
