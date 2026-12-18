from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo-root models/ by default (…/insightiq/models). Overridden in the container
# via INSIGHTIQ_MODEL_DIR=/app/models, where the folder is mounted read-only.
_DEFAULT_MODEL_DIR = str(Path(__file__).resolve().parents[2] / "models")


class Settings(BaseSettings):
    """Runtime settings, read from environment. The LLM key is server-side only."""

    model_config = SettingsConfigDict(env_prefix="INSIGHTIQ_", env_file=".env")

    catalog_path: str = "data/catalog.db"
    schema_version: int = 11
    # XLSX-1c: Excel imports are capped lower than CSV (1,000,000) because openpyxl's
    # pure-Python parse is slow. Overridable so tests can exercise the cap quickly.
    xlsx_max_rows: int = 200_000
    # Evaluation harness switch (server-side only; default off). When off, the eval-only
    # request fields on /api/ask are ignored and behaviour is unchanged.
    eval_mode: bool = False
    # Local embedding model (loaded offline from model_dir/model_name).
    model_dir: str = _DEFAULT_MODEL_DIR
    model_name: str = "all-MiniLM-L6-v2"
    # The read-only query worker's DuckDB memory limit. Lower this (e.g. "128MB") on a
    # small-RAM host (a free-tier container); the 2GB/1CPU reference deployment keeps
    # the default.
    worker_mem_limit: str = "512MB"
    # OpenAI-compatible provider. Read from UNPREFIXED env. The key is server-side
    # only: never returned by any route, logged, or placed in any test output.
    llm_base_url: str | None = Field(default=None, validation_alias="LLM_BASE_URL")
    llm_model: str | None = Field(default=None, validation_alias="LLM_MODEL")
    llm_api_key: str | None = Field(default=None, validation_alias="LLM_API_KEY")


settings = Settings()
