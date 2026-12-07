"""Rule-based vulnerability taxonomy.

Used to define retrieval ground truth without an LLM: a retrieved past finding is
"relevant" to a query finding when both map to the same security category.
Rules are evaluated in order; the first match wins. Matching is on the title
first (high precision), then the start of the description.
"""

import re

# Ordered: more specific categories first.
RULES: list[tuple[str, re.Pattern]] = [
    (
        "gas-optimization",
        re.compile(
            r"gas (optimi|sav|cost|usage|efficien)|cache (the )?array length|use (custom )?errors?|\+\+i|i\+\+|unchecked \{|storage (read|variable)s? (cache|multiple)|immutable|constant instead|public.*external|\bQA\b",
            re.I,
        ),
    ),
    ("reentrancy", re.compile(r"re-?entran|reenter|re-enter|callback|erc777|erc-777|onERC721Received|hook", re.I)),
    ("signature-replay", re.compile(r"signature|replay|ecrecover|nonce|eip-?712|permit|malleab", re.I)),
    (
        "oracle-price",
        re.compile(
            r"oracle|price feed|chainlink|twap|stale price|spot price|manipulat\w* (the )?price|price manipulation|latestRoundData",
            re.I,
        ),
    ),
    ("flash-loan", re.compile(r"flash ?loan|flash ?swap|same[- ]block|sandwich", re.I)),
    ("front-running-mev", re.compile(r"front-?run|back-?run|\bmev\b|slippage|deadline|race condition", re.I)),
    (
        "access-control",
        re.compile(
            r"access control|authoriz|unauthori[sz]ed|anyone can|any user can|missing (check|modifier)|onlyOwner|\bowner\b.*(can|only)|privilege|permission|lack of (access|auth)|msg\.sender",
            re.I,
        ),
    ),
    (
        "initialization-upgrade",
        re.compile(r"initiali[sz]|upgrad|proxy|delegatecall|selfdestruct|storage (collision|layout)|constructor", re.I),
    ),
    (
        "precision-rounding",
        re.compile(
            r"rounding|round (up|down)|precision|truncat|division (before|by zero)|divide before|decimals|dust|integer division",
            re.I,
        ),
    ),
    ("arithmetic", re.compile(r"overflow|underflow|casting|safecast|unsafe cast|integer", re.I)),
    (
        "dos-griefing",
        re.compile(
            r"denial of service|\bdos\b|grief|block(ed|s)? (the )?(withdraw|liquidat|transfer)|unbounded (loop|array)|out of gas|gas limit|stuck|locked|freeze|brick|cannot be (withdrawn|claimed|liquidated)",
            re.I,
        ),
    ),
    (
        "unchecked-call",
        re.compile(
            r"unchecked (return|transfer|call|send)|return value|safeTransfer|erc20 (return|approve)|fee[- ]on[- ]transfer|rebas|non-?standard (erc20|token)|low-?level call|approve\(",
            re.I,
        ),
    ),
    (
        "input-validation",
        re.compile(
            r"validat|zero address|address\(0\)|sanity|missing (check|require)|lack of (check|validation)|boundary|bounds|array length|mismatch",
            re.I,
        ),
    ),
    (
        "centralization-admin",
        re.compile(
            r"centrali[sz]|admin (can|could)|rug|malicious (owner|admin)|trust|single point|multisig|timelock", re.I
        ),
    ),
    (
        "accounting-logic",
        re.compile(
            r"accounting|incorrect|wrong|miscalculat|calculation|double[- ](count|spend)|incorrectly|logic|never (updated|reset|decrease)|not (updated|reset|accounted)|balance|reward|interest|liquidat|collateral|share|fee",
            re.I,
        ),
    ),
]

OTHER = "other"
# accounting-logic is a broad catch-all: it is kept as a label but never used to
# build queries, because "same category" would be too easy to satisfy.
QUERY_CATEGORIES = [name for name, _ in RULES if name not in {"gas-optimization", "accounting-logic"}]


def categorize(title: str, description: str = "", severity: str = "") -> str:
    """Return a category for a finding. Title is checked before description.

    Gas/QA severity reports are never security findings, whatever their wording.
    """
    if (severity or "").strip().lower() in {"gas", "qa"}:
        return "gas-optimization"
    # Title only: ground truth favours precision over recall. Description text
    # produced too many incidental keyword hits ("revert", "balance", "fee").
    for text in (title or "",):
        if not text:
            continue
        for name, pattern in RULES:
            if pattern.search(text):
                return name
    return OTHER
