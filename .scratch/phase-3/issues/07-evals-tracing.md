# 07: Eval harness and tracing

**What to build:** About 50 Eval questions scored for correctness, hit rate and figure accuracy, and a trace per Answer showing each step's time and model calls.

**Blocked by:** Phase 2 ticket 07

**Status:** claimed

- [x] Reports are saved and comparable between runs
- [x] Traces are stored locally; a hosted tracing service needs the analyst's account and approval

## Comments

2026-11-27. Built: 46 Eval questions, `make eval` (resumable, one HTML and JSON scorecard per configuration), steps saved per Answer with a Traces screen, a local step log, and Phoenix as an optional Compose profile.

Open:

- The full run. Only a few Questions have been run; 46 Questions in three modes take several days of Groq's free limit.
- Phoenix 22 asks for a login by default in Docker and refuses spans until one is set up or turned off. Waiting for the owner's choice, so scorecard trace links are not yet verified.
- Response caching is being designed separately.
- At the merge with `dev`: migration 0008 may need renumbering.
