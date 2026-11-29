"""Environment settings. Only secrets and bootstrap values live here; everything tunable lives in Supabase."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    supabase_url: str = field(default_factory=lambda: _env("HOWTO_SUPABASE_URL"))
    supabase_secret_key: str = field(default_factory=lambda: _env("HOWTO_SUPABASE_SECRET_KEY"))
    supabase_publishable_key: str = field(default_factory=lambda: _env("HOWTO_SUPABASE_PUBLISHABLE_KEY"))
    internal_api_key: str = field(default_factory=lambda: _env("HOWTO_INTERNAL_API_KEY"))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    openrouter_api_key: str = field(default_factory=lambda: _env("OPENROUTER_API_KEY"))
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    tavily_api_key: str = field(default_factory=lambda: _env("TAVILY_API_KEY"))
    exa_api_key: str = field(default_factory=lambda: _env("EXA_API_KEY"))
    keenable_api_key: str = field(default_factory=lambda: _env("KEENABLE_API_KEY"))
    sentry_dsn: str = field(default_factory=lambda: _env("SENTRY_DSN"))
    environment: str = field(default_factory=lambda: _env("HOWTO_ENV", "development"))
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(o for o in _env("HOWTO_ALLOWED_ORIGINS").split(",") if o)
    )
    version: str = "1.0.0"


settings = Settings()
