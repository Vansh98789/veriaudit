# Step 8: Feedback loop

**Headline:** Thumbs-down → candidate → reviewed → regression test that CI enforces.

```mermaid
flowchart LR
  A[User: thumbs-down on a finding] -->|POST /feedback<br/>trace_id, finding_id, reason| B[logs/feedback.jsonl]
  B --> C[python -m evals.feedback promote]
  T[logs/traces.jsonl<br/>finding + retrieved ids] --> C
  C --> D[datasets/candidates.jsonl<br/>approved: null]
  D -->|human sets approved / fixes category| E[python -m evals.feedback accept]
  E --> F[datasets/regression.jsonl]
  F --> G[CI gate: every case must pass]
```

## Steps

1. **Collect.** The UI sends `POST /feedback` with `trace_id`, `finding_id`, `rating` (`up`/`down`), `reason` (`irrelevant_precedent`, `wrong_severity`, `false_positive`, `missed_issue`, `other`) and an optional comment. Inputs are validated: the trace ID must match `^[A-Za-z0-9_-]+$`, and the comment is limited to 1,000 characters.
2. **Promote.** `python -m evals.feedback promote` joins each thumbs-down to its trace and builds a candidate: the original finding, a category from the taxonomy, and (for `irrelevant_precedent`) the chunk IDs the user rejected. Promoting is idempotent.
3. **Review.** A person sets `approved: true` or `false` and fixes `category` if the taxonomy got it wrong. Nothing reaches the test suite without review. Raw user feedback is noisy, and it may contain code the user doesn't want stored permanently.
4. **Accept.** `python -m evals.feedback accept` moves approved candidates to `regression.jsonl`. Candidates labelled `other` or `gas-optimization` are held back until they have a security category.
5. **Enforce.** `evals.ci_gate` runs every regression case against the production config. A case passes when a same-category precedent is in the top 5 and none of the rejected chunks is in the top 3.

## Tested

`tests/test_feedback_loop.py` runs the whole chain: a traced request, a thumbs-down through the real FastAPI route, a rejected malformed trace ID, idempotent promotion, approval, and acceptance into the regression set.

## Not done yet

The frontend does not have the thumbs-down button yet. The API, the trace link and the promotion tooling are ready for it.
