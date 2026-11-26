"""Measures the dense-only Baseline against hybrid Retrieval. Calls real Providers.

Run from `backend/`: `uv run python -m evals.run [--retrieval-only]`
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID
from app.db.session import make_session_factory
from app.main import create_app
from app.providers.base import ProviderError
from app.providers.factory import real_providers
from app.providers.llm import OpenAICompatibleChat

HERE = Path(__file__).parent
DATASET = "https://huggingface.co/datasets/G4KMU/t2-ragbench/resolve/main/data/FinQA"
TOLERANCE = 0.01  # allows the usual rounding to one decimal place
ATTEMPTS = 3  # the free per-minute limit may need waiting out
RERANK_SKIPPED = "Reranking was skipped, so this would not measure hybrid search."


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    source: str  # the page that answers it
    answers: list[float]  # every accepted way of writing the value


@dataclass(frozen=True)
class Result:
    id: str
    hit: bool
    correct: bool | None
    answer: str = ""


@dataclass(frozen=True)
class Scorecard:
    results: list[Result]

    @property
    def hit_rate(self) -> float:
        return sum(r.hit for r in self.results) / len(self.results)

    @property
    def correct_rate(self) -> float | None:
        marked = [r.correct for r in self.results if r.correct is not None]
        return sum(marked) / len(marked) if marked else None


def filing_name(source: str) -> str:
    return "-".join(Path(source).parts[-3:])  # ETR-2008-page_1.pdf


def is_correct(answer: str, accepted: Sequence[float], question: str = "") -> bool:
    """Whether the Answer states an accepted value that the Question did not already give."""
    given = set(_numbers(question))
    stated = [n for n in _numbers(re.sub(r"\[\d+\]", " ", answer)) if n not in given]
    return any(abs(n - a) <= TOLERANCE * abs(a) for n in stated for a in accepted)


def _numbers(text: str) -> list[float]:
    text = text.replace("−", "-").replace(",", "")
    text = re.sub(r"\(\$?(\d+(?:\.\d+)?)\)", r"-\1", text)  # (7.4) means -7.4
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]


def ingest(app: FastAPI, pages: Mapping[str, Path]) -> None:
    """Uploads each page that is not yet a finished Filing."""
    # Entering the client runs startup, which fails jobs left over from a stopped run.
    with TestClient(app) as client:
        _upload(client, pages)


def _upload(client: TestClient, pages: Mapping[str, Path]) -> None:
    for source, path in pages.items():
        files = {"file": (filing_name(source), path.read_bytes(), "application/pdf")}
        response = client.post("/filings", files=files)
        if response.status_code == 409:
            continue
        response.raise_for_status()
        job = client.get(f"/jobs/{response.json()['job_id']}").json()
        if job["status"] != "done":
            raise ProviderError(f"Could not ingest {source}: {job['error']}")
        print(f"ingested {filing_name(source)}", file=sys.stderr)


def evaluate(
    app: FastAPI, questions: Sequence[EvalQuestion], answer: bool = True, pause: float = 0
) -> Scorecard:
    settings: Settings = app.state.settings
    results = []
    for number, question in enumerate(questions):
        found = app.state.retrieval.retrieve(
            question.question, DEFAULT_USER_ID, settings.retrieval_k
        )
        hybrid = settings.retrieval_mode == "hybrid"
        if hybrid and not found.strength.reranked:
            raise ProviderError(RERANK_SKIPPED)
        wanted = filing_name(question.source)
        result = Result(
            question.id,
            hit=any(e.location.filing_name == wanted for e in found.evidence),
            correct=None,
        )
        if answer:
            if number:
                time.sleep(pause)
            done = _answer(app, question.question, pause)
            if hybrid and not done["reranked"]:
                raise ProviderError(RERANK_SKIPPED)
            content = done["content"]
            correct = is_correct(content, question.answers, question.question)
            result = replace(result, correct=correct, answer=content)
        results.append(result)
    return Scorecard(results)


def _answer(app: FastAPI, question: str, pause: float) -> dict[str, Any]:
    message = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(max(pause, 1) * 2)
        last = list(app.state.answering.answer(question, DEFAULT_USER_ID))[-1]
        if last.type == "done":
            return last.data
        message = last.data["message"]
    raise ProviderError(message)


def download(sources: Sequence[str], folder: Path) -> dict[str, Path]:
    pages = {}
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        for source in sources:
            path = folder / source
            if not path.exists():
                response = client.get(f"{DATASET}/{source}")
                response.raise_for_status()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(response.content)
            pages[source] = path
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true", help="no chat model calls")
    parser.add_argument("--pause", type=float, default=40, help="seconds between Answers")
    parser.add_argument("--database-url", default="postgresql+psycopg://localhost/filinglens_eval")
    arguments = parser.parse_args()

    folder = REPO_ROOT / "data" / "eval"
    base = Settings().model_copy(
        update={"database_url": arguments.database_url, "data_dir": folder}
    )
    migrations = Config(str(HERE.parent / "alembic.ini"))
    migrations.set_main_option("sqlalchemy.url", base.database_url)
    migrations.set_main_option("script_location", str(HERE.parent / "app/db/migrations"))
    command.upgrade(migrations, "head")

    questions = [
        EvalQuestion(**json.loads(line))
        for line in (HERE / "questions.jsonl").read_text().splitlines()
    ]
    pages = download((HERE / "corpus.txt").read_text().split(), folder / "pages")

    sessions = make_session_factory(base)
    providers = real_providers(base, sessions)
    groq = OpenAICompatibleChat(
        "Groq",
        base.groq_base_url,
        base.groq_api_key.get_secret_value(),
        base.groq_model,
        base.max_answer_tokens,
    )
    providers = replace(providers, chat=groq)

    scores = {}
    for mode in ("dense", "hybrid"):
        app = create_app(base.model_copy(update={"retrieval_mode": mode}), providers=providers)
        ingest(app, pages)
        scores[mode] = evaluate(app, questions, not arguments.retrieval_only, arguments.pause)

    print(f"{'mode':8} {'hit rate':>8} {'correct':>8}")
    for mode, card in scores.items():
        correct = "-" if card.correct_rate is None else f"{card.correct_rate:.0%}"
        print(f"{mode:8} {card.hit_rate:>8.0%} {correct:>8}")
    output = folder / "last-run.json"
    output.write_text(
        json.dumps(
            {mode: [r.__dict__ for r in card.results] for mode, card in scores.items()},
            indent=2,
        )
    )
    print(f"Per-question results: {output}")


if __name__ == "__main__":
    try:
        main()
    except ProviderError as error:
        sys.exit(str(error))
