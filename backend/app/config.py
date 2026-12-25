from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    travel_host: str = "travel.longobardo.me"
    # Required, no default: a missing variable must stop the start-up, not run with a known value.
    session_secret: str = Field(min_length=1)
    postgres_user: str = "travel"
    postgres_db: str = "travel"
    db_travel_password: str = "travel"
    postgres_host: str = "postgres"
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: str | None = None
    redis_db: int = 4
    openai_api_key: str = ""
    # Model per node: the presenter summary uses openai_model; understand, plan and the chat
    # title use openai_model_fast. Each tier falls back to its *_fallback model when the
    # primary call fails. README "Models" has the reasons and the prices.
    openai_model: str = "gpt-6.1-terra"
    openai_model_fallback: str = "gpt-6-luna"
    openai_model_fast: str = "gpt-6-luna"
    openai_model_fast_fallback: str = "gpt-6.1-terra"
    # Sent as reasoning_effort; empty omits it (models without reasoning, e.g. gpt-4.1).
    openai_reasoning_effort: str = "none"
    # MCP search results are cached in this Redis DB for this long (0 disables the cache).
    search_cache_redis_db: int = 8
    search_cache_ttl_secs: int = Field(default=900, ge=0)
    lastminute_mcp_url: str = "https://mcp.lastminute.com/mcp"
    # Search providers (app/agent/providers): remove a name to switch a provider off.
    mcp_providers: str = "lastminute,kiwi,fli,trivago,openmeteo,octotrip"
    # Self-hosted stdio servers, installed in the image by the Dockerfile; empty = off.
    fli_mcp_command: str = "/opt/fli/.venv/bin/fli-mcp"
    open_meteo_mcp_command: str = "node /opt/open-meteo-mcp/node_modules/open-meteo-mcp-server/dist/index.js"
    # mcp-sandbox wrapper that starts the stdio servers as UID/GID 1001, so they cannot read the
    # backend's /proc/<pid>/environ (secrets). Set by the Dockerfile; empty = same UID (dev).
    mcp_stdio_sandbox: str = ""
    admin_username: str = "admin"
    admin_password: str = Field(min_length=12)
    admin_email: str = "admin@example.com"
    # Agent state of a chat untouched for this long is deleted (messages stay). See README.
    checkpoint_retention_days: int = Field(default=90, ge=1)
    # Per-user rate limits (fixed window, Redis): agent messages, and the quick budget search
    # (1 LLM call + up to 2 provider searches) that falls back to the fixed brackets past it.
    agent_rate_limit: int = Field(default=30, ge=1)
    agent_rate_window_secs: int = Field(default=600, ge=1)
    budget_search_rate_limit: int = Field(default=10, ge=1)
    budget_search_rate_window_secs: int = Field(default=3600, ge=1)
    # Password reset e-mail (Stalwart via mail_internal). Empty smtp_host: no e-mail is sent
    # and the admin creates the reset link from the users page.
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    @property
    def checkpoint_conninfo(self) -> str:
        """libpq connection string for the LangGraph checkpointer (psycopg, same DB)."""
        from psycopg.conninfo import make_conninfo
        return make_conninfo(host=self.postgres_host, port=5432, dbname=self.postgres_db,
                             user=self.postgres_user, password=self.db_travel_password)

    @property
    def database_url(self) -> str:
        return (f"postgresql+asyncpg://{self.postgres_user}:{self.db_travel_password}"
                f"@{self.postgres_host}:5432/{self.postgres_db}")

@lru_cache
def get_settings() -> Settings:
    return Settings()
