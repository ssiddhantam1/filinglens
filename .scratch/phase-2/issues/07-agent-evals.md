# 07: Compare the agent with the plain path

**What to build:** The eval script reports the plain hybrid path against the agent.

**Blocked by:** 02, 05, 06

**Status:** ready-for-agent

- [ ] Reports correctness for both, and rejects runs where a check was silently skipped
- [ ] Eval questions for Table query, computed from the loaded data

## Comments

2026-11-26. The comparison is not finished: Groq's free daily limit (200K tokens per model) ran out.

- SEC questions, agent with gpt-oss-120b: 2/8, then 3/8 in the last complete run. Query fixes made after that run are only checked query by query.
- Entergy questions with gpt-oss-20b in both modes: plain hybrid 8/10. Agent 4/4 on the first four (plain hybrid had 3 of those 4), then the limit stopped it. That run used the code before the review fixes, so rerun the agent from scratch.

To finish, from `backend/`: `uv run python -m evals.run --resume`, then the same with `--questions evals/questions_sec.jsonl --modes agent`. One full comparison uses most of a day's limit.

Known limit: the Number check does no arithmetic, so a figure the Answer calculated (a difference or a percentage) is flagged as unverified and triggers the one rewrite.
