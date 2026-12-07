"""Query/document text construction shared by production RAG and the eval harness."""

import re

_URL = re.compile(r"https?://\S+")
_CODE_FENCE = re.compile(r"```.*?```", re.DOTALL)
_WS = re.compile(r"\s+")

# bge-small truncates at 512 tokens (~2000 chars). Anything past this is wasted
# compute, and for long reports the head is the only part that is embedded anyway.
MAX_VIEW_CHARS = 1800


def _clean(text: str) -> str:
    text = _CODE_FENCE.sub(" ", text or "")
    text = _URL.sub(" ", text)
    return _WS.sub(" ", text).strip()


def build_finding_query(finding: dict, view: str = "full") -> str:
    """Text embedded for a finding produced by the audit pipeline.

    view="full"       : legacy format (title, category, severity, description, recommendation)
    view="title_desc" : title + cleaned description only (no boilerplate labels, no code/URLs)
    """
    if view == "title_desc":
        title = _clean(finding.get("title", ""))
        desc = _clean(finding.get("description", ""))
        return f"{title}. {desc}"[:MAX_VIEW_CHARS]
    if view == "title":
        return _clean(finding.get("title", ""))
    return f"""
        Title: {finding.get("title", "")}
        Category: {finding.get("category", "")}
        Severity: {finding.get("severity", "")}
        Description: {finding.get("description", "")}
        Recommendation: {finding.get("recommendation", "")}
        """


def build_document_view(chunk_text: str, title: str, view: str = "full") -> str:
    """Text embedded for an indexed past-audit chunk."""
    if view == "title_desc":
        body = chunk_text
        m = re.search(r"Description:\s*(.*?)(?:\n\s*Proof of Concept:|\n\s*Recommendation:|\Z)", chunk_text, re.DOTALL)
        if m:
            body = m.group(1)
        return f"{_clean(title)}. {_clean(body)}"[:MAX_VIEW_CHARS]
    return chunk_text
