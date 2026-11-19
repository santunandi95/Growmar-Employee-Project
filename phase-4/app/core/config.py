from datetime import date
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_JWT_SECRET = "zenith-nova-local-dev-secret-key-change-in-production"
WEAK_JWT_SECRETS = {
    "",
    DEFAULT_DEV_JWT_SECRET,
    "changeme",
    "change-me",
    "secret",
    "password",
    "your-production-jwt-secret-here",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "local"
    database_url: str = "postgresql+psycopg://wos:wos@db:5432/ledgerforge"
    redis_url: str = "redis://redis:6379/0"
    jwt_secret: str = DEFAULT_DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    demo_today: date = date(2026, 9, 30)
    seed_on_start: str | bool = "auto"
    service_name: str = "ledgerforge"
    version: str = "1.0.0-rc1"

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        if isinstance(v, str):
            if v.startswith("postgres://"):
                return "postgresql+psycopg://" + v[len("postgres://"):]
            if v.startswith("postgresql://"):
                return "postgresql+psycopg://" + v[len("postgresql://"):]
        return v

    @model_validator(mode="after")
    def _validate_production_jwt_secret(self) -> "Settings":
        if str(self.env).strip().lower() in ("production", "prod"):
            sec = (self.jwt_secret or "").strip()
            if sec in WEAK_JWT_SECRETS or len(sec) < 16:
                raise ValueError(
                    "Invalid production configuration: JWT_SECRET must be explicitly set to a strong, "
                    "non-default secret (at least 16 characters) when ENV=production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
