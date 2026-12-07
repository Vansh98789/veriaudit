# Contributing

## Setup

```bash
cd backend
cp .env.example .env          # GROQ_API_KEY is required for the app; tests need no keys
uv sync                       # or: pip install -r evals/requirements.txt for tests and evals only
cd ../frontend && npm ci
```

Or run the whole stack with Docker: see the README.

## Before opening a pull request

```bash
cd backend
pytest -q                      # unit tests, no network or keys needed
ruff check evals tests src/config/llm.py src/security.py src/services/guardrails.py src/observability
python -m evals.ci_gate        # retrieval + safety + feedback-regression gate (same as CI)
cd ../frontend && npx eslint src && npm run build
```

CI (`.github/workflows/ci.yml`) runs the same checks. A PR can't merge if the eval gate fails.

## Rules for eval changes

- **Never edit a frozen split.** `MANIFEST.json` hashes every dataset. To change one, create a new version (`v2`) with a new manifest entry, and keep reporting the old version alongside it.
- **Tune on dev only.** Running a test split needs `--confirm-test`, and every run is logged to `backend/evals/runs/test_runs.log`. Run test once, after the change is chosen.
- **One lever per change.** Add a named config in `backend/evals/configs.py` (retrieval) or `evals/detection/run_detection.py` (detection), so every score change has one cause. Record it in `docs/eval/CHANGELOG.md`.
- **Thresholds only go up.** `backend/evals/thresholds.json` must not be lowered to make a PR pass.
- **Don't tune guardrail rules on the held-out attacks** (`heldout_cases()`). Add a new held-out set instead.
- **Regenerate the docs from runs** (`python -m evals.report`, `evals.failure_analysis`, `evals.safety.run_safety`) instead of typing numbers by hand.

## Changing the model or provider

Generation settings live in `backend/src/config/llm.py` (`GROQ_MODEL`, output cap, reasoning effort). After changing them, rerun the detection eval and the live safety suite, and record the before and after results in the changelog.
