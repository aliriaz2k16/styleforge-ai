"""
=====================================================================
SECTION: CONFIGURATION
=====================================================================
All settings are read from environment variables (or the .env file).
Nothing secret is ever hard-coded in the source - this is 12-factor config.

Why pydantic-settings?
  * Type-checked settings (a wrong type fails at startup, not mid-request).
  * One object you can import anywhere, or inject with Depends(get_settings).

Usage:
    from app.config import settings            # module-level singleton
    from app.config import get_settings        # FastAPI dependency / tests
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Read .env from the current folder OR the project root (when running from backend/).
    # Real environment variables (e.g. from docker-compose) always win over the file.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # ---------------- App ----------------
    app_name: str = "StyleForge AI"
    environment: str = "development"          # development | production
    log_level: str = "INFO"
    log_format: str = "text"                  # text (readable) | json (log aggregators)

    # ---------------- Database ----------------
    # Local default uses SQLite so you can start on Day 1 without Docker.
    # In docker-compose this is overridden with the PostgreSQL URL.
    database_url: str = "sqlite:///./styleforge.db"

    # ---------------- LLM ----------------
    # OpenAI chat model used by every agent (supervisor, extractors, reporting).
    llm_provider: str = "openai"             # shown in /health and the UI sidebar
    openai_api_key: str | None = None        # starts with sk-
    openai_model: str = "gpt-4o-mini"        # cheap + supports structured output
    openai_base_url: str | None = None       # optional: Azure/proxy/compatible endpoint
    llm_temperature: float = 0.0             # 0 = deterministic extraction
    llm_timeout_seconds: float = 60.0        # one LLM call may not hang the API forever
    llm_max_retries: int = 2                 # transient 429/5xx retries inside the client

    # ---------------- Graph safety ----------------
    # Max node hops per run. 1 supervisor + 7 workers = 8 in the longest plan,
    # so 25 leaves room while still stopping any accidental loop.
    graph_recursion_limit: int = 25
    # "auto"     -> PostgresSaver when DATABASE_URL is PostgreSQL, else MemorySaver
    # "memory"   -> always MemorySaver (pending approvals are lost on restart)
    # "postgres" -> always PostgresSaver (fails loudly if it cannot connect)
    checkpointer: str = "auto"

    # ---------------- Guardrails ----------------
    max_input_chars: int = 2000               # user request text
    max_document_chars: int = 15000           # tech pack text sent to the LLM

    # ---------------- Service auth ----------------
    # If set, callers of /agent and /approvals must send X-API-Key.
    # The bundled Streamlit UI does NOT send this header - leave it empty
    # when you use the UI; set it only for service-to-service deployments.
    service_api_key: str = ""

    # ---------------- Google APIs ----------------
    # Path to a Google service-account JSON key file.
    google_service_account_file: str | None = None
    google_sheets_spreadsheet_id: str | None = None   # target sheet for exports/imports
    google_drive_folder_id: str | None = None         # folder for tech packs/reports

    # ---------------- Observability ----------------
    # LangSmith reads its own env vars (LANGSMITH_TRACING, LANGSMITH_API_KEY,
    # LANGSMITH_PROJECT). We keep copies here only to show them in /health.
    langsmith_tracing: bool = False
    langsmith_project: str = "styleforge-ai"

    # ---------------- Uploads ----------------
    upload_dir: str = "./uploads"
    max_upload_mb: int = 15


@lru_cache
def get_settings() -> Settings:
    """Cached so the .env file is parsed only once."""
    return Settings()


settings = get_settings()
