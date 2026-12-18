"""Runtime configuration. Every value can be set with an ITIRAZ_* environment variable."""

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Public on purpose: they only let the demo start with zero setup. `env=prod` refuses them.
DEV_SECRETS = {
    "session_secret": "dev-only-session-secret-do-not-use-in-prod",
    "approval_secret": "dev-only-approval-secret-do-not-use-in-prod",
    "ops_secret": "dev-only-ops-secret-do-not-use-in-production",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ITIRAZ_", env_file=".env", extra="ignore")

    env: Literal["dev", "prod"] = "dev"
    host: str = "127.0.0.1"
    port: int = 8000

    database_url: str = "sqlite:///var/itiraz.db"
    checkpoint_path: str = "var/checkpoints.db"
    policies_dir: Path = PROJECT_ROOT / "data" / "policies"
    today: date | None = None  # pin "today" for reproducible evals

    session_secret: str = DEV_SECRETS["session_secret"]
    approval_secret: str = DEV_SECRETS["approval_secret"]
    ops_secret: str = DEV_SECRETS["ops_secret"]

    # Empty: run the MCP server in-process. Set: talk to it over streamable HTTP.
    mcp_url: str | None = None
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8100

    # Empty: embedded Qdrant held in memory. Set: a Qdrant server.
    qdrant_url: str | None = None
    embedding_provider: Literal["hashing", "fastembed"] = "hashing"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    llm_provider: Literal["offline", "openai_compatible", "anthropic"] = "offline"
    llm_model: str = ""
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "not-needed"
    llm_timeout_s: float = 60.0
    llm_reasoning_effort: str | None = None  # OpenAI-compatible servers; "none" turns thinking off in Ollama

    max_messages_per_minute: int = 30

    @model_validator(mode="after")
    def _no_dev_secrets_in_prod(self) -> "Settings":
        if self.env == "prod":
            weak = [k for k, v in DEV_SECRETS.items() if getattr(self, k) == v or len(getattr(self, k)) < 32]
            if weak:
                raise ValueError(f"set strong values (32+ chars) for: {', '.join(weak)}")
        return self

    def current_date(self) -> date:
        return self.today or date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()
