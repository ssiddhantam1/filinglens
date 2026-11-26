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

    retrieval_mode: Literal["hybrid", "dense"] = "hybrid"  # dense is the Baseline
    # Scores at or above these count towards the Strength signal.
    min_dense_score: float = 0.5
    min_rerank_score: float = 0.3

    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "google/gemma-4-31b-it:free"
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_base_url: str = "https://api.cloudflare.com/client/v4"
    cloudflare_daily_neurons: float = 10_000
    max_answer_tokens: int = 1000

    retrieval_k: int = 5  # Chunks of Evidence per Question
    max_prompt_tokens: int = 4000
