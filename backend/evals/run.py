"""Compares ways of answering the Eval questions. Calls real Providers.

- dense: the Baseline, meaning-based Retrieval alone
- hybrid: hybrid Retrieval, then an Answer (the plain path)
- agent: the agent over hybrid Retrieval

Run from `backend/`: `uv run python -m evals.run [--modes hybrid agent]`
"""

import argparse
import json
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.users import current_user
from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID
from app.db.session import make_session_factory
from app.evidence import FilingLocation
from app.main import create_app
from app.providers.base import ProviderError
from app.providers.factory import groq_chat, real_providers

HERE = Path(__file__).parent
DATASET = "https://huggingface.co/datasets/G4KMU/t2-ragbench/resolve/main/data/FinQA"
TOLERANCE = 0.01  # allows the usual rounding to one decimal place
ATTEMPTS = 3  # the free per-minute limit may need waiting out
RERANK_SKIPPED = "Reranking was skipped, so this would not measure hybrid search."
# Parts of the agent that, silently passed over, would leave it unmeasured.
REQUIRED = ("routing", "grading", "table", "verification", "rewrite")
MODES: dict[str, dict[str, Any]] = {
    "dense": {"retrieval_mode": "dense", "agent": False},
    "hybrid": {"retrieval_mode": "hybrid", "agent": False},
    "agent": {"retrieval_mode": "hybrid", "agent": True},
}


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    source: str  # the page that answers it, or "" when no Filing does
    answers: list[float]  # every accepted way of writing the value


@dataclass(frozen=True)
class Result:
    id: str
    hit: bool | None
    correct: bool | None
    answer: str = ""
    routes: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    figures: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class Scorecard:
    results: list[Result]

    @property
    def hit_rate(self) -> float | None:
        marked = [r.hit for r in self.results if r.hit is not None]
        return sum(marked) / len(marked) if marked else None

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


def save_results(path: Path, results: Mapping[str, Sequence[Result]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plain = {mode: [asdict(r) for r in found] for mode, found in results.items()}
    path.write_text(json.dumps(plain, indent=2))


def load_results(path: Path) -> dict[str, list[Result]]:
    if not path.is_file():
        return {}
    saved = json.loads(path.read_text())
    return {mode: [_result(fields) for fields in found] for mode, found in saved.items()}


def _result(fields: dict[str, Any]) -> Result:
    # JSON turns tuples into lists.
    values: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()}
    return Result(**values)


def ingest(app: FastAPI, pages: Mapping[str, Path]) -> None:
    """Uploads each page that is not yet a finished Filing."""
    app.dependency_overrides[current_user] = lambda: DEFAULT_USER_ID  # no account to sign in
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
            hit=any(
                isinstance(e.location, FilingLocation) and e.location.filing_name == wanted
                for e in found.evidence
            )
            if question.source
            else None,
            correct=None,
        )
        if answer:
            if number:
                time.sleep(pause)
            done = _answer(app, question.question, pause)
            if hybrid and "filings" in done["routes"] and not done["reranked"]:
                raise ProviderError(RERANK_SKIPPED)
            content = done["content"]
            correct = is_correct(content, question.answers, question.question)
            result = replace(
                result,
                correct=correct,
                answer=content,
                routes=tuple(done["routes"]),
                skipped=tuple(done["skipped"]),
                figures=tuple(done["figures"]),
            )
        results.append(result)
    return Scorecard(results)


def _answer(app: FastAPI, question: str, pause: float) -> dict[str, Any]:
    message = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(pause * 2)
        last = list(app.state.answering.answer(question, DEFAULT_USER_ID))[-1]
        if last.type != "done":
            message = last.data["message"]
        elif missed := [name for name in last.data["skipped"] if name in REQUIRED]:
            message = f"The agent passed over {', '.join(missed)}."
        else:
            return last.data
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
    parser.add_argument("--pause", type=float, default=60, help="seconds between Answers")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=["hybrid", "agent"])
    parser.add_argument("--questions", type=Path, default=HERE / "questions.jsonl")
    parser.add_argument("--no-web", action="store_true", help="the agent without Web search")
    parser.add_argument("--model", help="the Groq model that writes Answers and queries")
    parser.add_argument(
        "--resume", action="store_true", help="keep the results saved by an earlier, stopped run"
    )
    parser.add_argument("--database-url", default="postgresql+psycopg://localhost/filinglens_eval")
    arguments = parser.parse_args()

    folder = REPO_ROOT / "data" / "eval"
    settings = Settings()
    update: dict[str, Any] = {
        "database_url": arguments.database_url,
        "data_dir": folder,
        "sec_database_path": settings.sec_database,
    }
    if arguments.no_web:
        update["web_search"] = False
    if arguments.model:
        update["groq_model"] = arguments.model
    base = settings.model_copy(update=update)
    migrations = Config(str(HERE.parent / "alembic.ini"))
    migrations.set_main_option("sqlalchemy.url", base.database_url)
    migrations.set_main_option("script_location", str(HERE.parent / "app/db/migrations"))
    command.upgrade(migrations, "head")

    questions = [
        EvalQuestion(**json.loads(line)) for line in arguments.questions.read_text().splitlines()
    ]
    pages = download((HERE / "corpus.txt").read_text().split(), folder / "pages")

    sessions = make_session_factory(base)
    providers = real_providers(base, sessions)
    # Groq alone, waiting out its per-minute limit, so runs are comparable.
    providers = replace(
        providers,
        chat=groq_chat(base, max_wait=65),
        sql_chat=groq_chat(base, "sql", max_wait=65),
        small_chat=groq_chat(base, "small", max_wait=65),
    )

    name = "-".join(
        ["last-run", arguments.questions.stem, *(base.groq_model.split("/")[-1:])]
        + (["no-web"] if arguments.no_web else [])
    )
    output = folder / f"{name}.json"
    saved = load_results(output) if arguments.resume else {}
    scores: dict[str, Scorecard] = {}
    for mode in arguments.modes:
        app = create_app(base.model_copy(update=MODES[mode]), providers=providers)
        ingest(app, pages)
        done = saved.setdefault(mode, [])
        for question in questions:
            if any(result.id == question.id for result in done):
                continue
            if not arguments.retrieval_only and done:
                time.sleep(arguments.pause)
            card = evaluate(app, [question], not arguments.retrieval_only, arguments.pause)
            done += card.results
            save_results(output, saved)  # after each, so a stopped run can be resumed
            print(f"{mode} {question.id} correct={card.results[0].correct}", file=sys.stderr)
        scores[mode] = Scorecard(done)

    print(f"{'mode':8} {'hit rate':>8} {'correct':>8}")
    for mode, card in scores.items():
        print(_row(mode, card))
    print(f"Per-question results: {output}")


def _row(mode: str, card: Scorecard) -> str:
    hits = "-" if card.hit_rate is None else f"{card.hit_rate:.0%}"
    correct = "-" if card.correct_rate is None else f"{card.correct_rate:.0%}"
    return f"{mode:8} {hits:>8} {correct:>8}"


if __name__ == "__main__":
    try:
        main()
    except ProviderError as error:
        sys.exit(str(error))
