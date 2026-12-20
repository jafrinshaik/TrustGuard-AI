"""Central configuration. Every secret / environment-specific value comes from env vars."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()  # does not override variables that are already set in the real environment

APP_NAME = "TrustGuard AI"
APP_VERSION = "1.0.0"

MAX_MESSAGE_CHARS = 2000          # hard cap on untrusted customer text
REPEAT_WINDOW_DAYS = 30           # look-back window for repeated-request detection
REPEAT_THRESHOLD = 3              # prior non-approved requests in window => HIGH signal


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    gemini_model: str
    gemini_timeout_seconds: float
    frontend_urls: tuple[str, ...]
    auto_seed: bool
    log_level: str
    # Secrets: repr=False so they can never leak through logging / debugging output.
    gemini_api_key: str | None = field(default=None, repr=False)
    admin_api_key: str | None = field(default=None, repr=False)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    frontend = _clean(os.getenv("FRONTEND_URL")) or "http://localhost:3000"
    origins = tuple(o.strip().rstrip("/") for o in frontend.split(",") if o.strip())
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        database_url=_clean(os.getenv("DATABASE_URL")) or "sqlite:///./trustguard.db",
        gemini_model=_clean(os.getenv("GEMINI_MODEL")) or "gemini-3.8-flash",
        gemini_timeout_seconds=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "25")),
        frontend_urls=origins,
        auto_seed=_as_bool(os.getenv("AUTO_SEED"), True),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        gemini_api_key=_clean(os.getenv("GEMINI_API_KEY")),
        admin_api_key=_clean(os.getenv("ADMIN_API_KEY")),
    )
