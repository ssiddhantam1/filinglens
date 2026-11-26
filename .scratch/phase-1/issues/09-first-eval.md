# 09: First 10 Eval questions

**What to build:** A manual script measures dense-only Baseline against hybrid on one company's T2-RAGBench questions.

**Blocked by:** 07

**Status:** ready-for-human

- [x] 10 Eval questions with expected answers in backend/evals/
- [x] Script reports retrieval hit rate and answer correctness for both modes
- [x] Real Providers are called only by this script

## Comments

Built and tested with fake Providers. The first real run needs the keys in `.env`.
