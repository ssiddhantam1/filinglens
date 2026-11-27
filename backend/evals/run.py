"""Scores each way of answering on the Eval questions. Calls real Providers.

- dense: the Baseline, meaning-based Retrieval alone
- hybrid: hybrid Retrieval, then an Answer (the plain path)
- agent: the agent over hybrid Retrieval

Run `make eval` from the repository root, which also starts Phoenix for the traces.
"""

import argparse
import hashlib
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

from app import tracing
from app.api.users import current_user
from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID
from app.db.session import make_session_factory
from app.main import create_app
from app.providers.base import ProviderError
from app.providers.cloudflare import EMBED_MODEL, RERANK_MODEL
from app.providers.factory import Providers, groq_chat, real_providers
from app.providers.llm import OpenAICompatibleChat
from evals.cache import RunStore, digest
from evals.model_cache import ModelCache
from evals.questions import QUESTIONS, load
from evals.report import REPORTS, Run, save, summarise
from evals.runner import Meter, Paused, Runner
from evals.scoring import filing_name

HERE = Path(__file__).parent
DATASET = "https://huggingface.co/datasets/G4KMU/t2-ragbench/resolve/main/data/FinQA"
# On Groq like the others, with a free limit of its own, and writes no Answers.
JUDGE_MODEL = "qwen/qwen3.8-27b"
MAX_WAIT = 65  # seconds: enough to wait out a per-minute limit
MODES: dict[str, dict[str, Any]] = {
    "dense": {"retrieval_mode": "dense", "agent": False},
    "hybrid": {"retrieval_mode": "hybrid", "agent": False},
    "agent": {"retrieval_mode": "hybrid", "agent": True},
}
# The settings that shape an Answer. Changing one starts a run of its own.
SHAPING = (
    "retrieval_k",
    "max_prompt_tokens",
    "max_answer_tokens",
    "max_small_tokens",
    "min_dense_score",
    "min_rerank_score",
    "grading",
    "verification",
    "table_query",
    "web_search",
    "web_results",
)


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


def download(sources: list[str], folder: Path) -> dict[str, Path]:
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


def _git(*arguments: str) -> str:
    done = subprocess.run(
        ["git", *arguments], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def code_version() -> tuple[str, str]:
    """The commit, and a digest of the app's code as it is on disk.

    The digest ignores commits and the evals, so neither discards saved Answers.
    """
    # A scorecard saved by an earlier run is not a change to what was scored.
    paths = ("backend", "sample", ":!backend/evals/reports")
    dirty = bool(_git("status", "--porcelain", "--", *paths))
    commit = _git("rev-parse", "--short", "HEAD") + ("+changes" if dirty else "")
    listed = _git("ls-files", "--cached", "--others", "--exclude-standard", "--", "backend/app")
    held = [
        (name, hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest())
        for name in sorted(listed.splitlines())
        if (REPO_ROOT / name).is_file()
    ]
    return commit, digest(held)


def _create_database(url: str) -> None:
    target = make_url(url)
    server = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        held = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}
        )
        if not held.first():
            quoted = server.dialect.identifier_preparer.quote(str(target.database))
            connection.execute(text(f"CREATE DATABASE {quoted}"))
    server.dispose()
    migrations = Config(str(HERE.parent / "alembic.ini"))
    migrations.set_main_option("sqlalchemy.url", url)
    migrations.set_main_option("script_location", str(HERE.parent / "app/db/migrations"))
    command.upgrade(migrations, "head")


def _require_phoenix(endpoint: str) -> None:
    try:
        if not endpoint:
            raise httpx.ConnectError("no endpoint")
        httpx.get(endpoint.removesuffix("/v1/traces"), timeout=5).raise_for_status()
    except httpx.HTTPError:
        sys.exit("Eval runs are traced in Phoenix, which is not running. Use `make eval`.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--only", nargs="+", metavar="ID", help="ask only these Questions")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--pause", type=float, default=20, help="seconds between Answers")
    parser.add_argument("--no-web", action="store_true", help="the agent without Web search")
    parser.add_argument("--model", help="the Groq model that writes Answers and queries")
    parser.add_argument("--judge-model", default=JUDGE_MODEL)
    parser.add_argument("--no-model-cache", action="store_true", help="ask every model call afresh")
    parser.add_argument("--note", default="", help="a line to print on the scorecard")
    parser.add_argument("--report-only", action="store_true", help="no model calls")
    parser.add_argument(
        "--database-url", default="postgresql+psycopg://localhost/filinglens_scores"
    )
    arguments = parser.parse_args()

    questions = load(arguments.questions)
    if unknown := set(arguments.only or []) - {q.id for q in questions}:
        sys.exit(f"No such Question: {', '.join(sorted(unknown))}")
    chosen = [q for q in questions if not arguments.only or q.id in arguments.only]

    folder = REPO_ROOT / "data" / "eval"
    settings = Settings()
    update: dict[str, Any] = {
        "database_url": arguments.database_url,
        "data_dir": folder,
        "sec_database_path": settings.sec_database,
        "tracing_project": "filinglens-eval",
    }
    if arguments.no_web:
        update["web_search"] = False
    if arguments.model:
        update["groq_model"] = arguments.model
    update["answer_cache"] = False  # every Answer measured must be made
    base = settings.model_copy(update=update)

    corpus = (HERE / "corpus.txt").read_text().split()
    if not base.sec_database.is_file():
        sys.exit("Load the SEC data first (see backend/evals/README.md): sec_data needs it.")
    models = {
        "answers": base.groq_model,
        "routing, grading and checks": base.groq_small_model,
        "judge": arguments.judge_model,
        "embeddings": EMBED_MODEL,
        "reranking": RERANK_MODEL,
    }
    commit, code = code_version()
    fingerprint = digest(
        code,
        {key: value for key, value in models.items() if key != "judge"},
        {name: getattr(base, name) for name in SHAPING},
        corpus,
        hashlib.sha256((REPO_ROOT / "backend" / "uv.lock").read_bytes()).hexdigest(),
        base.sec_database.stat().st_size,
    )
    store = RunStore(folder / "runs" / fingerprint, arguments.judge_model)
    run = Run(date.today(), commit, fingerprint, models, arguments.note)
    unfinished: dict[tuple[str, str], str] = {}
    paused = ""

    if not arguments.report_only:
        if not base.groq_api_key.get_secret_value():
            sys.exit("Set GROQ_API_KEY in .env.")
        _require_phoenix(base.tracing_endpoint)
        _create_database(base.database_url)
        meter = Meter()
        reuse = base.eval_model_cache and not arguments.no_model_cache
        providers = _providers(base, meter, reuse)
        apps = {
            mode: create_app(base.model_copy(update=MODES[mode]), providers=providers)
            for mode in arguments.modes
        }
        # Loading the corpus may reuse embeddings. Answering does not, so that one mode's
        # Question embedding never makes the next mode look faster.
        loading = real_providers(base, make_session_factory(base))
        ingest(create_app(base, providers=loading), download(corpus, folder / "pages"))
        judge_chat = OpenAICompatibleChat(
            "Groq",
            base.groq_base_url,
            base.groq_api_key.get_secret_value(),
            arguments.judge_model,
            max_tokens=2000,
            reasoning_effort="none",
            max_wait=MAX_WAIT,
        )
        runner = Runner(apps, store, judge_chat, meter, pause=arguments.pause)
        try:
            unfinished = runner.run(chosen)
        except Paused as stopped:
            unfinished, paused = stopped.unfinished, str(stopped)
        finally:
            tracing.flush()

    records = store.load(questions)
    summary = summarise(run, questions, arguments.modes, records, unfinished)
    page = save(REPORTS, summary, questions, records)
    for mode, totals in summary["modes"].items():
        correct = "-" if totals["correct"] is None else f"{totals['correct']:.0%}"
        print(f"{mode:8} finished {totals['finished']}/{len(questions)}  correct {correct}")
    print(f"Scorecard: {page}")
    if paused:
        sys.exit(f"Paused: {paused}\nRun `make eval` again later to carry on.")


def _providers(settings: Settings, meter: Meter, reuse: bool) -> Providers:
    """Groq alone for every chat model, with no fallback, so no run mixes models."""
    sessions = make_session_factory(settings)
    cache = ModelCache(sessions, meter)

    def chat(task: Any) -> Any:
        model = groq_chat(
            settings,
            task,
            max_wait=MAX_WAIT,
            sleep=meter.sleep,
            on_usage=cache.used if reuse else meter.add,
        )
        if not reuse:
            return model
        name = settings.groq_small_model if task == "small" else settings.groq_model
        limit = settings.max_small_tokens if task == "small" else settings.max_answer_tokens
        return cache.wrap(model, f"{name} {task} {limit}")

    fresh = settings.model_copy(update={"embedding_cache": False})
    providers = real_providers(fresh, sessions)
    return meter.watch(
        replace(providers, chat=chat("answer"), sql_chat=chat("sql"), small_chat=chat("small"))
    )


if __name__ == "__main__":
    try:
        main()
    except ProviderError as error:
        sys.exit(str(error))
