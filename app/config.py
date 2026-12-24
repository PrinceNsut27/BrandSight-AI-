"""Application configuration loaded from environment variables with safe defaults."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Environment-driven configuration for BrandSight AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BrandSight AI"
    app_env: Literal["development", "testing", "production"] = "development"
    database_url: str = "sqlite:///./data/brandsight.db"
    database_echo: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    streamlit_server_port: int = 8501
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
