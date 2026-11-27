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
- Phoenix runs without a login, the owner's choice on 2026-11-27. The README says how to turn it on; those steps have not been tried.
- Response caching is being designed separately.
- At the merge with `dev`: migration 0008 may need renumbering.
- Detailed traces (inputs and outputs per step, failed runs, retention) added 2026-11-27 at the owner's request. Migration 0009 may also need renumbering at the merge.
- Fixed 2026-11-27: a Table query could divide amounts by a million yet label them USD. Such queries are now refused, and the Number check verifies nothing against one. Changes the query prompt, so earlier SEC Eval results are not comparable.
