"""Application configuration loaded from environment variables."""

from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed environment settings for Twiggy Genie."""

    APP_NAME: str = "Twiggy Genie"
    APP_VERSION: str = "1.0.0"

    DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'twiggy_genie.db').as_posix()}"

    JWT_SECRET: str = "dev-super-secret-twiggy-jwt-key-change-in-prod"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    SEED_DATA_DIR: Path = BACKEND_DIR / "seed_data"
    SIMULATOR_TICK_SECONDS: float = 4.0
    HIGH_VALUE_THRESHOLD: float = 2000.0
    CONFIRMATION_TTL_MINUTES: int = 10

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
