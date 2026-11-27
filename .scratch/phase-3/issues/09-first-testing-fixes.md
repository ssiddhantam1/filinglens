# 09: Fixes from first testing

**What to build:** Rate limits are explained in plain words, Questions about how things stand now reach the web, and Answers show their Markdown.

**Blocked by:** 06

**Status:** resolved

- [x] A rate-limited or busy model or search says to try again later
- [x] A Question about the present searches the web as well as the Filings, even when the router is unavailable
- [x] Answers render Markdown with Citations as buttons, and load or link nothing the model names

## Comments

2026-11-26. When this was reported, every router and grader call had been refused (429), so the agent had fallen back to the Filings. Touches Phase 2 code, to keep in mind when merging: `answering/now.py` (new) and its use in `Agent._route`, and one sentence each in the router's web source and the grader's instructions. The prompt changes can move Eval results, so they are not comparable with runs made before them.
