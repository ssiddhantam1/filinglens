from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).parents[3]


class Settings(BaseSettings):
    """Everything configurable, read from the environment and `.env`."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost/filinglens"
    data_dir: Path = REPO_ROOT / "data"  # uploaded Filings
    max_upload_mb: int = 25

    sec_database_path: Path | None = None  # defaults to sec/facts.duckdb under data_dir

    @property
    def sec_database(self) -> Path:
        return self.sec_database_path or self.data_dir / "sec" / "facts.duckdb"

    # Signs session tokens. Left empty, one is made and kept in the data folder.
    jwt_secret: SecretStr = SecretStr("")
    session_days: int = 7
    secure_cookies: bool = False  # turn on when served over https
    allow_registration: bool = True

    # Tracing stays on this computer. The log is a JSON line per step under data_dir/traces.
    # An endpoint, such as http://localhost:6006/v1/traces for Phoenix, also sends each step
    # there with what it read and wrote.
    trace_log: bool = True
    trace_retention_days: int = 30  # then a Question's saved steps are removed
    tracing_endpoint: str = ""
    tracing_project: str = "filinglens"

    # Caches, kept in Postgres.
    embedding_cache: bool = True  # the same text is never embedded twice
    answer_cache: bool = True  # the same Question over the same sources reuses its Answer
    answer_cache_hours: int = 24  # for this long after it was made
    eval_model_cache: bool = True  # Eval runs only: an identical prompt reuses its reply

    retrieval_mode: Literal["hybrid", "dense"] = "hybrid"  # dense is the Baseline
    # Scores at or above these count towards the Strength signal.
    min_dense_score: float = 0.5
    min_rerank_score: float = 0.3

    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    groq_small_model: str = "openai/gpt-oss-20b"  # routes, grades and verifies
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "google/gemma-4-31b-it:free"
    # The last resort, after Groq and OpenRouter, and only when a key is set. Google may use
    # free-tier content to improve its products, so it should see public filings only.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    gemini_model: str = "gemma-4-31b-it"  # any model of the Gemini API
    # Thinking may use up the reply's tokens. Gemma takes only "minimal" (off) or "high".
    gemini_reasoning_effort: str = "minimal"
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_base_url: str = "https://api.cloudflare.com/client/v4"
    cloudflare_daily_neurons: float = 10_000
    max_answer_tokens: int = 1000
    max_small_tokens: int = 800  # includes the small model's reasoning

    retrieval_k: int = 5  # Chunks of Evidence per Question
    max_prompt_tokens: int = 4000

    # The agent. With it off, an Answer comes from Retrieval alone (the plain path).
    agent: bool = True
    grading: bool = True
    verification: bool = True  # the Number check and the supported-claims check
    table_query: bool = True  # needs the SEC data to be loaded
    web_search: bool = True  # sends searches to public search engines
    web_results: int = 3
