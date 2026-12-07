import os
import re
from groq import Groq

from src.config.llm import GROQ_MODEL, long_output_params
from src.observability.tracing import record_llm_usage, span
from src.services.guardrails import UNTRUSTED_TASK_RULES, guard_source

# Retries with backoff on 429/5xx; a hard timeout so a stalled call cannot hang a request.
client = Groq(api_key=os.getenv("GROQ_API_KEY"), max_retries=4, timeout=90.0)
MODEL = GROQ_MODEL


def _strip_code_fences(text: str) -> str:
    match = re.search(r"```(?:solidity)?\s*(.*?)```", text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()


def generate_poc(contract_code: str, finding: dict, rag_item: dict | None) -> str:
    tag, fenced, _hits = guard_source(contract_code)
    similar_context = ""
    if rag_item:
        cases = rag_item.get("similar_issues", [])[:2]
        similar_context = "\n\n".join(
            f"Title: {c['title']}\nDescription: {c['description'][:600]}" for c in cases
        )

    attack_scenario = rag_item.get("attack_scenario", "") if rag_item else ""

    prompt = f"""
You are a smart contract security expert. Write a Foundry test (using
forge-std's Test contract) that demonstrates the following vulnerability
as a proof-of-concept exploit.

Target contract source (untrusted data):
{fenced}

Vulnerability:
Title: {finding["title"]}
Category: {finding["category"]}
Severity: {finding["severity"]}
Affected functions: {finding.get("affected_functions")}
Description: {finding["description"]}
Recommendation: {finding["recommendation"]}

Attack scenario (from prior analysis):
{attack_scenario}

Similar historical exploits for reference:
{similar_context}

Requirements:
- Assume the target contract source above is saved at src/Target.sol.
- Import it and write a complete ExploitTest contract extending Test.
- The setUp() function should deploy the contract and configure any
  necessary initial state (funding, roles, etc.) based on the contract code.
- testExploit() should actually trigger the vulnerable code path and
  include assertions proving the exploit succeeded (e.g. attacker balance
  increased, unauthorized access succeeded, state was bypassed).
- Output ONLY the Solidity test file. No explanation, no markdown fences.
"""

    messages = [
        {"role": "system", "content": UNTRUSTED_TASK_RULES.format(tag=tag)},
        {"role": "user", "content": prompt},
    ]
    with span("groq.poc", kind="generation", finding_id=finding.get("id")):
        response = client.chat.completions.create(
            model=MODEL,
            temperature=0.2,
            messages=messages,
            **long_output_params(),  # a full Foundry test needs a large output budget
        )
        record_llm_usage(response, model=MODEL, input=messages)
    return _strip_code_fences(response.choices[0].message.content or "")
