"""Process settings, read from environment variables (see ``.env.example``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://clipforge:clipforge@localhost:5432/clipforge"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = _REPO_ROOT / "data"
    config_dir: Path = _REPO_ROOT / "config"
    prompts_dir: Path = _REPO_ROOT / "prompts"
    models_dir: Path = _REPO_ROOT / "models"

    # Auth: single user. Empty password disables login (local development only).
    admin_password: str = ""
    session_secret: str = "change-me"
    session_days: int = 30
    cookie_secure: bool = False

    # Provider keys. The Anthropic and Gemini SDKs read their own variables directly.
    elevenlabs_api_key: str = ""
    soniox_api_key: str = ""
    google_drive_api_key: str = ""  # Drive downloads of link-shared files (not the Gemini key)

    # Ingest
    ytdlp_proxy: str = ""
    ytdlp_pot_base_url: str = ""
    max_source_height: int = 1080
    allow_local_sources: bool = False  # file:// and plain paths; development only

    # Retention: full-quality sources are deleted this many days after ingest.
    source_retention_days: int = 7

    cta_text: str = "Толық нұсқасы — арнада"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg3(cls, value: str) -> str:
        """Hosting platforms hand out ``postgres://`` URLs; SQLAlchemy needs the driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
