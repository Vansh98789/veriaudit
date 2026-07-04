import os
import json
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


def _summarize_slither(slither_data: dict) -> list[dict]:
    findings = []
    if not isinstance(slither_data, dict):
        return findings
    detectors = slither_data.get("results", {}).get("detectors", [])
    for d in detectors:
        findings.append(
            {
                "check": d.get("check"),
                "impact": d.get("impact"),
                "confidence": d.get("confidence"),
                "description": d.get("description", "")[:300],
            }
        )
    return findings


def analyze_with_llm(code: str, analysis: dict) -> dict:

    features = analysis.get("features", {})
    slither_summary = _summarize_slither(analysis.get("slither", {}))

    max_code_chars = 3000
    code_snippet = (
        code
        if len(code) <= max_code_chars
        else code[:max_code_chars] + "\n... [truncated]"
    )

    prompt = f"""
You are a senior smart contract auditor. Analyze the contract and return ONLY a raw JSON object — no markdown, no backticks, no explanation outside the JSON.

## Contract Source
```solidity
{code_snippet}
```

## Extracted Features
- Contracts: {features.get("contracts", [])}
- Public functions: {features.get("public_functions", [])}
- External functions: {features.get("external_functions", [])}
- Payable functions: {features.get("payable_functions", [])}
- Private functions: {features.get("private_functions", [])}
- Internal functions: {features.get("internal_functions", [])}
- State variables ({features.get("state_variable_count", 0)}): {features.get("state_variables", [])}

## Slither Findings
{slither_summary}

Return this exact JSON structure:

{{
  "contract_name": "string",
  "compiler_version": "string",
  "audit_summary": {{
    "total_findings": 0,
    "critical": 0,
    "high": 0,
    "medium": 0,
    "low": 0,
    "info": 0,
    "overall_risk": "Critical | High | Medium | Low",
    "executive_summary": "string"
  }},
  "findings": [
    {{
      "id": "F-01",
      "title": "string",
      "severity": "Critical | High | Medium | Low | Info",
      "category": "string (e.g. Reentrancy, Access Control, Arithmetic)",
      "description": "string",
      "affected_functions": ["string"],
      "exploit_scenario": "string",
      "recommendation": "string",
      "references": ["string (e.g. SWC-107, EIP-XXX)"]
    }}
  ],
  "code_quality": {{
    "naming_conventions": "Pass | Fail",
    "compiler_warnings": "Pass | Fail",
    "test_coverage": "Unknown",
    "notes": "string"
  }},
  "disclaimer": "string"
}}
"""

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {
                "role": "system",
                "content": "You are an expert smart contract security auditor. You must respond with only valid raw JSON. No markdown formatting, no backticks, no prose outside the JSON object.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,  # lower = more deterministic JSON
    )

    raw = response.choices[0].message.content.strip()

    # Strip accidental markdown code fences if model misbehaves
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        # Return a structured error instead of crashing
        return {
            "error": "Failed to parse LLM response as JSON",
            "detail": str(e),
            "raw_response": raw,
        }
