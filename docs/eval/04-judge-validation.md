# Step 4: Judge validation

**Headline:** The LLM judge stays off until it agrees with human labels on at least 85% of pairs, with Cohen's kappa of at least 0.6. **Status: not yet measured.** The 50-pair sample is built; human labels are pending.

## Why a judge is needed

The rule grader (Step 3) can't label findings whose titles don't name a bug class, and Step 1 showed it mislabels some that do. An LLM can read both descriptions, but its answer is not trusted until it is checked against people.

## Procedure

```bash
cd backend
python -m evals.judge_validation sample   # done: 50 pairs -> evals/datasets/judge_labels.jsonl
python -m evals.judge_validation label    # human: y/n per pair; the rule label is hidden
python -m evals.judge_validation score    # needs GEMINI_API_KEY; writes evals/runs/judge_validation.json
```

- **Sample.** 50 (query, retrieved) pairs from the dev runs of `baseline` and `hybrid`, ranks 1–3. Mixing a weak and a strong config gives both relevant and irrelevant pairs; 15 of the 50 are relevant according to the rule grader. The sample is drawn from dev only.
- **Labelling.** The labeller sees both titles and descriptions and answers "same root-cause vulnerability class?". The rule label is hidden while labelling.
- **Judge.** Prompt `relevance-v1` (`backend/evals/graders/llm_judge.py`) on **Gemini `gemini-3.5-flash-lite`**, pinned, temperature 0, JSON response mode, about 190 tokens per pair. Unparseable answers count as "not relevant", which counts against the judge.
- **Why a different provider.** Generation runs on Groq (`openai/gpt-oss-120b`). The judge comes from a different model family, so a model is never grading its own family's outputs, which is a known source of favourable bias.
- **Why flash-lite.** On 2026-12-06, `gemini-3.5/3.7/3.8-flash` returned 503 or 504 for this key, and `gemini-2.5-flash` is closed to new users. Flash-lite answered in under a second. Validation decides whether it is good enough. To compare a larger model, set `JUDGE_MODEL` and rescore. The result records the model used.
- **Pass criteria.** Agreement ≥ 0.85 and kappa ≥ 0.6. Kappa is required because raw agreement looks good when most pairs are "not relevant".
- **Same report for the rule grader.** `score` also reports the rule grader's agreement and kappa against the same human labels. That measures the label noise behind the Step 2 numbers.

## Result

| | Agreement | Cohen's kappa | Trusted |
|---|---|---|---|
| LLM judge | pending | pending | no |
| Rule grader | pending | pending | n/a |

Fill this table from `backend/evals/runs/judge_validation.json` after scoring. If the judge fails, the `disagreements` list in that file shows what to change in the prompt. Bump `PROMPT_VERSION` and rescore. A prompt tuned this way must then be checked on a fresh labelled sample, otherwise the agreement number is tuned to the labels.
