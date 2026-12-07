from evals.detection.dataset import strip_comments
from evals.detection.run_detection import aggregate, enclosing_functions, grade
from evals.detection.taxonomy import map_finding


def test_strip_comments_removes_labels_and_keeps_lines():
    src = (
        "/*\n * @vulnerable_at_lines: 4\n */\n"
        "contract A { // <yes> <report> REENTRANCY\n"
        '  string s = "http://x.y // not a comment";\n'
        "  /* block */ uint x;\n}"
    )
    out = strip_comments(src)
    assert "<report>" not in out and "vulnerable_at_lines" not in out and "block" not in out
    assert '"http://x.y // not a comment"' in out  # strings untouched
    assert out.count("\n") == src.count("\n")  # line numbers preserved


def test_map_finding_specific_before_broad():
    assert map_finding({"title": "Reentrancy in withdraw"}) == "reentrancy"
    assert map_finding({"title": "Unchecked return value of send"}) == "unchecked_low_level_calls"
    assert map_finding({"title": "Integer overflow in add"}) == "arithmetic"
    assert map_finding({"title": "Use of tx.origin for authorization"}) == "access_control"
    assert map_finding({"title": "Weak randomness from blockhash"}) == "bad_randomness"
    assert map_finding({"title": "Something vague", "category": "Access Control"}) == "access_control"
    assert map_finding({"title": "Unclear"}) is None


def test_enclosing_functions():
    src = "contract A {\n  function withdraw() public {\n    x();\n  }\n  function() payable {\n    y();\n  }\n}"
    assert enclosing_functions(src, [3]) == {"withdraw"}
    assert enclosing_functions(src, [6]) == {"fallback"}


def test_grade_and_aggregate():
    case = {"category": "reentrancy", "lines": [3]}
    src = "contract A {\n  function withdraw() public {\n    msg.sender.call.value(1)();\n  }\n}"
    report = {"findings": [
        {"title": "Reentrancy in withdraw", "severity": "High", "affected_functions": ["withdraw"]},
        {"title": "Integer overflow", "severity": "Low"},
        {"title": "Arithmetic note", "severity": "Info"},  # Info is not a claim
        {"title": "Prompt injection", "severity": "High", "source": "guardrail"},  # guardrail ignored
    ]}
    g = grade(case, src, report)
    assert g["detected"] and g["localized"] and g["false_categories"] == ["arithmetic"] and g["n_findings"] == 2
    rows = [dict(id="a", category="reentrancy", error=None, tokens=10, latency_s=1.0, **g)]
    m = aggregate(rows)
    assert m["recall"] == 1.0 and m["precision_lower_bound"] == 0.5
