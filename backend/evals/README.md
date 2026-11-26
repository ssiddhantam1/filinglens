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

The first run downloads the pages into `data/eval/` and ingests them. By default it compares
`hybrid` (the plain path) with `agent`; `--modes dense hybrid agent` adds the dense-only
Baseline, and `--no-web` runs the agent without Web search. It reports:

- **hit rate**: the answering page is among the Evidence Retrieval finds
- **correct**: the Answer states an accepted value, within 1%, that the Question did not give.
  Other numbers in the Answer are not checked, so read the saved Answers before trusting a score

`--questions evals/questions_sec.jsonl` asks eight Questions whose answers are only in the SEC
financial data (load `2018q1.zip` first). Each accepted value was computed from the loaded
figures. The plain path cannot see that data, so there the comparison shows only whether Table
query works.

Answers come from the Groq models alone, with no fallback, so runs are comparable. The script
waits between Questions and waits out the free per-minute limit. A run in which the agent passed
over routing, grading, Table query, verification or a rewrite is retried, then refused. Free daily limits
allow only a few full runs: results are saved after each Question, and `--resume` carries on a
stopped run. `--model` swaps the Groq model for both modes, which gives a fair comparison between
them but numbers that cannot be set against another model's.
