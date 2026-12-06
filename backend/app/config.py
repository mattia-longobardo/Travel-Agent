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
    openai_model: str = "gpt-4.1"
    # Short JSON extraction/classification (intake, scout); the presenter keeps openai_model.
    openai_model_fast: str = "gpt-4.1-mini"
    lastminute_mcp_url: str = "https://mcp.lastminute.com/mcp"
    admin_username: str = "admin"
    admin_password: str = Field(min_length=12)
    admin_email: str = "admin@example.com"
    # Agent state of a chat untouched for this long is deleted (messages stay). See README.
    checkpoint_retention_days: int = Field(default=90, ge=1)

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
