import os
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv(override=False)


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="VIGIL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    app_name: str = "VIGIL v1.0"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cors_origin_regex: str = ""

    database_url: str = "sqlite:///./data/vigil.db"

    jwt_secret: str = "dev-only-change-me-vigil-jwt-secret-key-2026"
    credential_key: str = "dev-only-change-me-vigil-aes256-master-key-2026"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    enable_demo_login: bool = True
    auto_seed_demo: bool = True
    cookie_secure: bool = False
    cookie_samesite: str = ""
    allow_production_orders: bool = False
    delta_stale_seconds: int = 15

    models_dir: str = "./models"
    execution_mode: str = "PAPER"
    stale_feed_minutes: int = 15

    # Forensic AI (server-side only; read directly from env without exposing to frontend)
    llm_provider: str = "none"  # "none" | "gemini" | "openai"
    llm_model: str = "gemini-2.5-flash"
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_cors_origin_regex(self) -> str:
        if self.cors_origin_regex.strip():
            return self.cors_origin_regex.strip()
        if os.getenv("RENDER") or self.env.lower() == "production":
            return r"https://.*\.(onrender\.com|vercel\.app|pages\.dev)"
        return ""

    @property
    def models_path(self) -> Path:
        path = Path(self.models_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

