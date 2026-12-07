import os
import json
import re
from groq import BadRequestError, Groq

from src.config.llm import GROQ_MODEL, json_task_params
from src.observability.tracing import record_llm_usage, span

# Retries with backoff on 429/5xx; a hard timeout so a stalled call cannot hang a request.
client = Groq(api_key=os.getenv("GROQ_API_KEY"), max_retries=4, timeout=90.0)


def llm_call(current_finding: dict, similar_cases: list):
    context = "\n\n".join(
        [
            f"""
[{i + 1}] Title: {item["title"]}
Severity: {item["severity"]}
Source: {item["source"]} / {item.get("contest", "N/A")}

Description:
{item["text"]}
"""
            for i, item in enumerate(similar_cases)
        ]
    )

    finding_text = f"""
Title: {current_finding["title"]}
Category: {current_finding["category"]}
Severity: {current_finding["severity"]}
Description: {current_finding["description"]}
Recommendation: {current_finding["recommendation"]}
"""

    prompt = f"""
You are a professional smart contract security auditor.

Current Analysis:
{finding_text}

Similar Real Vulnerabilities From Past Audits (numbered):
{context}

Tasks:
1. For each numbered similar case, briefly explain (1-2 sentences) why it is relevant to the current issue. If it is NOT relevant, say "not relevant".
2. Give an overall attack scenario for the current issue, informed by these precedents.
3. Give a refined severity estimate for the current issue.
4. Give a refined recommendation.

Return ONLY valid JSON, no markdown fences, no preamble:

{{
    "attack_scenario": "",
    "refined_severity": "",
    "refined_recommendation": "",
    "case_relevance": [
        {{"index": 1, "relevant": true, "reason": ""}},
        {{"index": 2, "relevant": true, "reason": ""}}
    ]
}}
"""

    empty = {
        "attack_scenario": None,
        "refined_severity": None,
        "refined_recommendation": None,
        "case_relevance": [],
    }
    messages = [{"role": "user", "content": prompt}]
    with span("groq.rag", kind="generation"):
        try:
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                temperature=0.2,
                **json_task_params(),
            )
        except BadRequestError:
            return {**empty, "error": "Model output failed JSON validation"}
        record_llm_usage(response, model=GROQ_MODEL, input=messages)
    raw = response.choices[0].message.content or ""

    # Strip markdown fences if the model adds them anyway
    cleaned = re.sub(r"```json\s*|\s*```", "", raw).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {**empty, "error": "unparseable model output"}
