from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Read from environment variables, then the repo-root .env. LLM_* configures the OpenAI-compatible client (services/llm)."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    app_name: str = "KnowFlow API"
    database_url: str = "postgresql+asyncpg://knowflow:knowflow@localhost:5432/knowflow"
    jwt_secret: str = ""  # required, at least 32 characters
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    reset_token_minutes: int = 30
    allow_registration: bool = True  # local default; set false when deployed (POST /auth/register then answers 403)
    cookie_secure: bool = False  # set true when served over HTTPS
    frontend_url: str = "http://localhost:5173"  # base of the password reset link
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")  # never printed: use .get_secret_value() only when sending
    llm_model: str = ""  # no default on purpose: take a model name from the provider's current docs
    llm_timeout_s: float = Field(default=30, gt=0)
    llm_max_retries: int = Field(default=3, ge=0)  # retries after the first try, for 429 and 5xx only
    llm_max_output_tokens: int = Field(default=700, ge=1)
    storage_backend: str = "local"
    storage_dir: str = "var/uploads"  # relative paths are resolved against the repo root (git-ignored)
    max_upload_mb: int = Field(default=10, ge=1)
    hf_home: str = ""  # optional Hugging Face cache folder for the semantic models (HF_HOME)
    embed_batch_size: int = Field(default=16, ge=1)  # texts per encoder call

    @property
    def storage_path(self) -> Path:
        path = Path(self.storage_dir).expanduser()
        return path if path.is_absolute() else REPO_ROOT / path

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
