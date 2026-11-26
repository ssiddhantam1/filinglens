from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).parents[3]


class Settings(BaseSettings):
    """Everything configurable, read from the environment and `.env`."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost/filinglens"
    data_dir: Path = REPO_ROOT / "data"  # uploaded Filings
    max_upload_mb: int = 25
