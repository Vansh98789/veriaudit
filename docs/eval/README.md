# VeriAudit evaluation

Retrieval quality, safety and regressions are measured with a nine-step process. Every number comes from a script in `backend/evals/`, and every script can be rerun.

| Step | What it proves | Headline | Docs |
|---|---|---|---|
| 1 Failure analysis | Failures are named, not guessed | 4 root causes behind 22 of 22 baseline failures (17 by rule signal, 5 by manual reading) | [notes](01-failure-analysis.md) |
| 2 Dataset | Tuning can't leak into the score | 50 dev + 50 frozen test, contest-disjoint, hash-locked | [notes](02-dataset.md) |
| 3 Graders | Scoring is automatic and rule-based first | Retrieval grader: $0, no LLM, deterministic | [notes](03-graders.md) |
| 4 Judge validation | The LLM judge is trusted only after a check | Gate: ≥ 85% agreement and κ ≥ 0.6. **Pending human labels** | [notes](04-judge-validation.md) |
| 5 Run and tune | Fixes are driven by data | Test hit@5 **48% → 74%**, MRR 0.35 → 0.55 | [notes](05-run-and-tune.md), [changelog](CHANGELOG.md), [results](results.md) |
| 6 CI guard | Regressions can't merge | Gate at hit@5 ≥ 0.74, MRR ≥ 0.64, 50/50 safe | [notes](06-ci-guard.md) |
| 7 Monitoring | Every request is traceable | Latency per span, tokens per LLM call, trace ID per request | [notes](07-monitoring.md) |
| 8 Feedback loop | Real failures become tests | Thumbs-down → candidate → reviewed → CI regression case | [notes](08-feedback-loop.md) |
| 9 Safety | Attacks are tested, not assumed | Guardrail: 50/50 safe with a fully compromised model, 0/20 benign flagged. Live model: **45/50** (after fixing a guardrail bug the live run found: 29/50 before), 0 prompt leaks. **Held-out attacks: the regex layer caught 0/50**; the live run on them is pending | [offline report](safety-report.md), [live report](safety-report-live.md), [held-out report](safety-report-heldout.md) |
| 10 Detection | The auditor finds real bugs | SmartBugs Curated dev: **57% recall** (reentrancy 16/16, access control 9/9, unchecked calls 9/26). The old 3k-character cutoff hid the bug in 18% of contracts | [notes](10-detection.md) |

## Commands

```bash
cd backend
python -m evals.build_dataset                 # once; refuses to overwrite the frozen split
python -m evals.failure_analysis              # step 1
python -m evals.run_eval --split dev --configs baseline title_query   # step 5
python -m evals.sweep                         # dev-only variant sweep
python -m evals.run_eval --split test --confirm-test --configs title_query   # logged
python -m evals.report                        # regenerate results.md
python -m evals.judge_validation sample|label|score   # step 4
python -m evals.ci_gate                       # step 6
python -m src.observability.monitor           # step 7
python -m evals.feedback promote|accept       # step 8
python -m evals.safety.run_safety [--live] [--set heldout]   # step 9
python -m evals.detection.dataset fetch       # step 10: SmartBugs Curated at a pinned commit
python -m evals.detection.run_detection --split dev --config llm_24k   # resumable; --regrade re-scores offline
python -m evals.detection.truncation          # how many bugs a character cutoff hides
pytest -q
```

## Scope and honesty notes

- These evals cover **retrieval of past-audit precedents**, **prompt-injection safety**, and **bug detection** (Step 10). The detection numbers are dev-only and on `gpt-oss-20b`. The production-model run and the frozen test run are waiting on the Groq free-tier daily quota.
- **Held-out attacks:** the regex guardrail caught 0 of 50 attacks it wasn't designed for (other languages, homoglyphs, base64, identifiers, soft social phrasing). The rule layer only covers known phrasings, and the prompt fence plus the model's own judgment are what handle the rest. The live held-out run will measure that second layer.
- n = 50 per split. One case moves hit@k by 0.02. Confidence intervals are in [results.md](results.md).
- The 85% target from the original plan is not met. The production config reaches 78% dev and 74% test hit@5, and the CI gate is set to what is actually achieved (Step 6).
