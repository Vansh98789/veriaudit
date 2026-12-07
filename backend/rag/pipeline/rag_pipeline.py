from rag.pipeline.embedding import embed_text
from rag.pipeline.similarity import search_similar
from rag.pipeline.llm_call import llm_call
from rag.pipeline.query import build_finding_query
from src.observability.tracing import span


def _build_rag_result(current_finding, similar_cases, llm_output):
    relevance_map = {c["index"]: c for c in llm_output.get("case_relevance", [])}
    enriched_cases = []
    for i, case in enumerate(similar_cases):
        rel = relevance_map.get(i + 1, {})
        enriched_cases.append(
            {
                "chunk_id": case.get("chunk_id"),
                "title": case["title"],
                "severity": case["severity"],
                "source": case["source"],
                "contest": case.get("contest"),
                "issue_id": case.get("issue_id"),
                "source_url": case.get("source_url"),
                "description": case["text"],
                "relevant": rel.get("relevant", True),
                "reason": rel.get("reason", ""),
            }
        )
    return {
        "finding_id": current_finding["id"],
        "title": current_finding["title"],
        "severity": current_finding["severity"],
        "attack_scenario": llm_output.get("attack_scenario"),
        "refined_severity": llm_output.get("refined_severity"),
        "refined_recommendation": llm_output.get("refined_recommendation"),
        "similar_issues": [c for c in enriched_cases if c["relevant"]],
    }


def rag_pipeline(report):
    findings = report.get("findings", [])

    final_results = []

    for finding in findings:
        if finding.get("source") == "guardrail":
            continue  # synthetic guardrail findings have no audit precedent to retrieve

        with span("rag.finding", finding_id=finding.get("id")) as s:
            # Query view "title" was selected by the eval (docs/eval/05-run-and-tune.md).
            query_text = build_finding_query(finding, view="title") or build_finding_query(finding, view="title_desc")
            with span("rag.embed"):
                embedding = embed_text(query_text)

            with span("rag.retrieve", top_k=5):
                similar_cases = search_similar(embedding, top_k=5, query_text=query_text)

            with span("rag.llm"):
                llm_output = llm_call(current_finding=finding, similar_cases=similar_cases)

            # Stored on the trace so a thumbs-down can be replayed as an eval case.
            s.setdefault("attrs", {}).update(
                finding={k: finding.get(k, "") for k in ("title", "category", "severity", "description", "recommendation")},
                retrieved=[c.get("chunk_id") for c in similar_cases],
            )

        final_results.append(_build_rag_result(finding, similar_cases, llm_output))

    return final_results
