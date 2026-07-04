from rag.pipeline.embedding import embed_text
from rag.pipeline.similiarity import search_similar
from rag.pipeline.llm_call import llm_call


def _build_rag_result(current_finding, similar_cases, llm_output):
    relevance_map = {c["index"]: c for c in llm_output.get("case_relevance", [])}
    enriched_cases = []
    for i, case in enumerate(similar_cases):
        rel = relevance_map.get(i + 1, {})
        enriched_cases.append(
            {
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
    findings = report["findings"]

    final_results = []

    for finding in findings:
        finding_text = f"""
        Title: {finding["title"]}
        Category: {finding["category"]}
        Severity: {finding["severity"]}
        Description: {finding["description"]}
        Recommendation: {finding["recommendation"]}
        """

        embedding = embed_text(finding_text)

        similar_cases = search_similar(embedding, top_k=5)

        llm_output = llm_call(current_finding=finding, similar_cases=similar_cases)

        final_results.append(_build_rag_result(finding, similar_cases, llm_output))

    return final_results
