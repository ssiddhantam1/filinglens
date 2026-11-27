# Evals

30 Eval questions in `questions.jsonl`, five of each type, asked in up to three modes, scored,
and traced.

| Type           | Count | Answered by                                    |
| -------------- | ----- | ---------------------------------------------- |
| `lookup`       | 5     | One figure stated on one Filing page           |
| `calculation`  | 5     | Arithmetic on figures from one page            |
| `multi_step`   | 5     | Figures from two pages, then arithmetic        |
| `sec_data`     | 5     | The SEC financial data (Table query)           |
| `current`      | 5     | Facts about today, which only the web has      |
| `unanswerable` | 5     | Nothing: the right reply says it does not know |

The set was 46 until 2026-11-27, trimmed to save the free limits. Questions whose expected page
or SEC figure had a second plausible source went first.

The five `finqa_*` questions come from the FinQA part of
[T2-RAGBench](https://huggingface.co/datasets/G4KMU/t2-ragbench) (CC BY 4.0, arXiv 2506.12071);
the others were written from the same pages and from the loaded SEC figures. `corpus.txt` lists
every Entergy page in the dev and test splits. All are loaded, so pages that answer no question
act as distractors. Each page is its own one-page Filing.

Each line of the file has the question, its `type`, the `expected` answer in words, and where it
comes from: `sources` (corpus pages) or `sec_rows` (company, tag, period and value). `answers`
lists accepted numbers and `phrases` accepted names. `current` facts carry `as_of`: check them
before a run, as they go out of date.

## Run

This is the only code that calls real Providers, so it needs your Groq and Cloudflare keys in
`.env`. It also needs PostgreSQL (it creates the `filinglens_scores` database), Docker running
for Phoenix, and the SEC data, loaded once from `backend/`:

```bash
uv run python -m app.tablequery.load ../data/sec/2018q1.zip
```

Then, from the repository root:

```bash
make eval
```

`make eval ARGS="--only lookup_1 sec_4"` asks a few. `--modes agent` runs one mode, `--no-web`
runs the agent without Web search, `--model` swaps the Groq answer model for every mode, and
`--report-only` rebuilds the scorecard from saved results without calling any model.

The first run downloads the pages into `data/eval/` and ingests them.

### Stopping and carrying on

Each Answer and each judgement is saved as soon as it is made, under
`data/eval/runs/<configuration>/`. When a free limit is reached the run pauses and writes a
partial scorecard; run `make eval` again later and it carries on. Thirty questions in two
modes is more than one day of Groq's free daily limit.

The configuration covers the code in `backend/app`, `uv.lock`, the models, the settings that
shape an Answer, the corpus and the size of the SEC data. Changing any of these starts a new
run, so one scorecard never mixes two versions. Changing the evals alone keeps saved Answers:
rewording a question asks it again, and changing its expected answer only judges it again.

Eval runs never reuse a saved Answer. An identical prompt to the same model does reuse its
earlier reply (`--no-model-cache` asks afresh), so a repeated run spends little of the free
limit. Those Answers count their tokens but are left out of the latency scores.

### Fair comparison

- Every mode uses the same Groq models, with **no fallback Provider**.
- An Answer is not saved if a step of the agent was passed over, or reranking was skipped.
- The judge is a different model from the one that writes Answers.
- The tables compare only the questions that every selected mode has finished.

## Scores

Scorecards are saved to `backend/evals/reports/` as `<date>-<commit>-<configuration>.html` with
the same numbers in `.json`. Each page lists earlier ones from that folder. Commit the ones worth
keeping.

- **Correct**: the judge agrees with the expected answer and, where it is a number or a name,
  the Answer also states it. A looked-up figure must match within 0.1%, others within 1%.
- **Retrieval hit**: everything expected was in the Evidence the model was given.
- **Faithful claims** and **citation accuracy**: from the judge, claim by claim.
- **Figures verified**: the Number check, run the same way over every mode.
- **Seconds** and **tokens**: per Answer, without rate-limit waits or the judge.

A high score is not proof. The exact match looks for the expected number anywhere in the Answer,
and the judge is a model, so read the Answers on the page before trusting a difference.

## Traces

Every step of every Answer is traced. A JSON line per step (name, time, model, tokens, error,
tied by `trace_id`) is written to `traces/trace.jsonl` in the data folder, here `data/eval/`.
It holds no Question or Answer text. `make eval` also sends the steps to
[Arize Phoenix](https://github.com/Arize-ai/phoenix) on this computer, with what each step read
and wrote, and the scorecard links each Answer to its trace.

Phoenix is optional elsewhere and off by default. `make traces` starts it to browse
(http://localhost:6006), `make app-traced` runs the app sending to it, and `make traces-stop`
frees its memory.
