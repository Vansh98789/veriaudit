"""Map a model finding onto the SmartBugs Curated (DASP-10) categories.

Ordered rules, first match wins. Specific categories come before broad ones:
"unchecked return value of send" must be unchecked_low_level_calls, not
access_control. Matching uses the finding title, then its category field.
"""

from __future__ import annotations

import re

CATEGORIES = [
    "reentrancy",
    "unchecked_low_level_calls",
    "arithmetic",
    "bad_randomness",
    "time_manipulation",
    "front_running",
    "short_addresses",
    "denial_of_service",
    "access_control",
    "other",
]

RULES: list[tuple[str, re.Pattern]] = [
    ("reentrancy", re.compile(r"re-?entran|re-?enter", re.I)),
    ("unchecked_low_level_calls", re.compile(
        r"unchecked (return|call|send|low[- ]level|external call|result)|return value|unhandled|"
        r"low[- ]level call|call\.value|\.send\(|\bsend\(\) |unchecked (\w+ )?(call|send)|ignored return|"
        r"result of (call|send)|not checked|without checking", re.I)),
    ("arithmetic", re.compile(r"overflow|underflow|arithmetic|integer (wrap|truncat)|wrap-?around", re.I)),
    ("bad_randomness", re.compile(r"random|blockhash|block\.hash|predictable|entropy|\bprng\b|weak seed", re.I)),
    ("time_manipulation", re.compile(r"timestamp|block\.timestamp|\bnow\b|time manipulation|time dependen|miner.{0,20}time", re.I)),
    ("front_running", re.compile(r"front-?run|transaction[- ]order|race condition|\btod\b|\bmev\b|sandwich", re.I)),
    ("short_addresses", re.compile(r"short address|msg\.data\.length|payload (size|length)", re.I)),
    ("denial_of_service", re.compile(
        r"denial[- ]of[- ]service|\bdos\b|gas limit|unbounded|block gas|griefing|out of gas|"
        r"stuck|locked funds|can be blocked|revert.{0,30}(loop|fallback|refund)", re.I)),
    ("access_control", re.compile(
        r"access control|unauthori[sz]ed|unrestricted|unprotected|missing (modifier|onlyowner|access|check on caller)|"
        r"onlyowner|anyone can|any user can|tx\.origin|selfdestruct|suicide|delegatecall|"
        r"arbitrary (storage|write|location)|privilege|permission|ownership|owner can be|"
        r"constructor (name|typo)|wrong constructor|initiali[sz]", re.I)),
    ("other", re.compile(r"uninitiali[sz]ed (storage|pointer|struct|local)|storage pointer|shadow", re.I)),
]

# Findings at these severities are not counted as claims about vulnerabilities.
IGNORED_SEVERITIES = {"Info"}


def map_finding(finding: dict) -> str | None:
    for text in (finding.get("title") or "", finding.get("category") or ""):
        for name, pattern in RULES:
            if pattern.search(text):
                return name
    return None
