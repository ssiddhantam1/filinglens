# Eval questions

Ten Eval questions about Entergy (ETR), taken from the FinQA part of
[T2-RAGBench](https://huggingface.co/datasets/G4KMU/t2-ragbench) (CC BY 4.0, arXiv 2506.12071).

- `questions.jsonl`: each Question, the page that answers it, and the accepted values. Each value
  was recomputed from that page. Dataset rows whose stated answer did not follow from the page
  were left out.
- `corpus.txt`: every Entergy page in the dev and test splits. All are loaded, so the pages that
  answer no Question act as distractors. Each page is its own one-page Filing.

## Run

This is the only code that calls real Providers, so it needs your keys in `.env`. From `backend/`:

```bash
createdb filinglens_eval
```

```bash
uv run python -m evals.run --retrieval-only
```

```bash
uv run python -m evals.run
```

The first run downloads the pages into `data/eval/` and ingests them. It reports, for the
dense-only Baseline and for hybrid Retrieval:

- **hit rate**: the answering page is among the Evidence found
- **correct**: the Answer states an accepted value, within 1%, that the Question did not give.
  Other numbers in the Answer are not checked, so read the saved Answers before trusting a score

Answers come from the Groq model alone, with no fallback, so runs are comparable. The script waits
between Questions to stay under the free per-minute limit.
