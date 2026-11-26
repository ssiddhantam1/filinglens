# 09: First 10 Eval questions

**What to build:** A manual script measures dense-only Baseline against hybrid on one company's T2-RAGBench questions.

**Blocked by:** 07

**Status:** resolved

- [x] 10 Eval questions with expected answers in backend/evals/
- [x] Script reports retrieval hit rate and answer correctness for both modes
- [x] Real Providers are called only by this script

## Comments

Built and tested with fake Providers. The first real run needs the keys in `.env`.

First real runs, 2026-11-26, 10 Eval questions:

| Run                          | Mode   | Hit rate | Correct |
| ---------------------------- | ------ | -------- | ------- |
| Tables stored alone          | dense  | 90%      | 0%      |
| Tables stored alone          | hybrid | 90%      | 30%     |
| Tables with introducing text | dense  | 90%      | 40%     |
| Tables with introducing text | hybrid | 90%      | 80%     |

The table fix was diagnosed on these same questions, so the later scores are optimistic. Hit rate counts the answering page, not the Chunk that holds the answer, which is why it did not show the problem. Hybrid still misses finqa_dev_107 and finqa_dev_319.
