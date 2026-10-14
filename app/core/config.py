from datetime import date
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "local"
    database_url: str = "postgresql+psycopg://wos:wos@db:5432/ledgerforge"
    redis_url: str = "redis://redis:6379/0"
    jwt_secret: str = "zenith-nova-local-dev-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    demo_today: date = date(2026, 9, 30)
    seed_on_start: bool = False
    service_name: str = "ledgerforge"
    version: str = "0.1.0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
