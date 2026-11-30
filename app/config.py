"""Live config from Supabase (edited in the portal), cached in memory with a short TTL.

If Supabase is unreachable we keep serving the last good config, and on a cold start
with no config at all we fall back to built-in defaults so the API never hard-fails.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from . import db

log = logging.getLogger("howto")
TTL_SECONDS = 60

DEFAULT_WEIGHTS = {"relevance": 0.30, "price": 0.25, "trust": 0.15, "freshness": 0.10, "distance": 0.10, "completeness": 0.10}

DEFAULT_SETTINGS: dict[str, Any] = {
    "search_providers": ["keenable", "tavily", "exa"],
    "results_per_provider": 8,
    "max_candidates": 24,
    "max_clarifying_questions": 1,
    "cache_ttl_hours": {"default": 24},
    "default_radius_km": {"DE": 30, "PK": 25},
    "default_region": "DE",
    "fx_rates": {"EUR_PKR": 320.0},
    "queries_per_device_per_day": 4,
    "queries_per_ip_per_minute": 10,
    "global_queries_per_day": 2000,
    "provider_daily_quota": {"tavily": 30, "exa": 60, "keenable": 3000, "groq": 1800},
    "require_auth": True,
    "require_source_for_numbers": True,
    "show_alternatives": True,
    "feedback_enabled": True,
    "maintenance_mode": False,
    "retention_days": 90,
}

DEFAULT_MODELS = [
    {"role": "fast", "provider": "groq", "model": "openai/gpt-oss-120b", "priority": 10},
    {"role": "fast", "provider": "groq", "model": "openai/gpt-oss-20b", "priority": 20},
    {"role": "fast", "provider": "openrouter", "model": "openrouter/free", "priority": 30},
    {"role": "extract", "provider": "groq", "model": "openai/gpt-oss-120b", "priority": 10},
    {"role": "extract", "provider": "groq", "model": "openai/gpt-oss-20b", "priority": 20},
    {"role": "extract", "provider": "openrouter", "model": "openrouter/free", "priority": 30},
]


@dataclass
class Config:
    regions: dict[str, dict[str, Any]] = field(default_factory=dict)
    cities: list[dict[str, Any]] = field(default_factory=list)
    intents: dict[str, dict[str, Any]] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    weights: list[dict[str, Any]] = field(default_factory=list)
    prompts: dict[str, str] = field(default_factory=dict)
    models: list[dict[str, Any]] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    ui_texts: dict[str, dict[str, str]] = field(default_factory=dict)
    theme: dict[str, Any] = field(default_factory=dict)
    loaded_at: float = 0.0
    from_defaults: bool = True

    # ── helpers ──
    def setting(self, key: str, default: Any = None) -> Any:
        if key in self.settings:
            return self.settings[key]
        return DEFAULT_SETTINGS.get(key, default)

    def weights_for(self, region: str | None, intent: str | None) -> dict[str, float]:
        best, best_rank = DEFAULT_WEIGHTS, -1
        for w in self.weights:
            if w.get("region") not in (None, region) or w.get("intent") not in (None, intent):
                continue
            rank = (w.get("region") is not None) * 2 + (w.get("intent") is not None)
            if rank > best_rank:
                best, best_rank = w["weights"], rank
        return {**DEFAULT_WEIGHTS, **best}

    def sources_for(self, region: str, group: str) -> list[dict[str, Any]]:
        return [s for s in self.sources if s["region"] == region and s["status"] == "active" and group in s["groups"]]

    def source_group(self, intent: str) -> str:
        return self.intents.get(intent, {}).get("source_group", "howto")

    def models_for(self, role: str) -> list[dict[str, Any]]:
        ms = [m for m in self.models if m["role"] == role and m.get("enabled", True)]
        return sorted(ms or [m for m in DEFAULT_MODELS if m["role"] == role], key=lambda m: m["priority"])

    def city(self, region: str | None, name: str | None) -> dict[str, Any] | None:
        if not name:
            return None
        n = name.strip().lower()
        for c in self.cities:
            if region and c["region"] != region:
                continue
            if c["name"].lower() == n or n in [a.lower() for a in c.get("aliases") or []]:
                return c
        return None

    def trust_for_domain(self, region: str, domain: str) -> float | None:
        best: tuple[int, float] | None = None
        for s in self.sources:
            if s["region"] != region:
                continue
            sd = s["domain"].split("/")[0]
            if domain == sd or domain.endswith("." + sd):
                L = len(s["domain"])
                if best is None or L > best[0]:
                    best = (L, float(s["trust"]))
        return best[1] if best else None


_cache = Config()
_lock = asyncio.Lock()


async def _load() -> Config:
    tables = await asyncio.gather(
        db.select("regions", {"select": "*", "enabled": "eq.true"}),
        db.select("cities", {"select": "*"}),
        db.select("intent_types", {"select": "*", "enabled": "eq.true", "order": "sort"}),
        db.select("sources", {"select": "*", "status": "eq.active"}),
        db.select("ranking_weights", {"select": "*"}),
        db.select("prompts", {"select": "*"}),
        db.select("models", {"select": "*"}),
        db.select("settings", {"select": "*"}),
        db.select("ui_texts", {"select": "*"}),
        db.select("theme_tokens", {"select": "*"}),
    )
    regions, cities, intents, sources, weights, prompts, models, sett, texts, theme = tables
    ui: dict[str, dict[str, str]] = {}
    for t in texts:
        ui.setdefault(t["lang"], {})[t["key"]] = t["text"]
    return Config(
        regions={r["code"]: r for r in regions},
        cities=cities,
        intents={i["key"]: i for i in intents},
        sources=sources,
        weights=weights,
        prompts={p["key"]: p["body"] for p in prompts},
        models=models,
        settings={s["key"]: s["value"] for s in sett},
        ui_texts=ui,
        theme={t["mode"]: t["tokens"] for t in theme},
        loaded_at=time.time(),
        from_defaults=False,
    )


async def get_config(force: bool = False) -> Config:
    global _cache
    if not force and _cache.loaded_at and time.time() - _cache.loaded_at < TTL_SECONDS:
        return _cache
    async with _lock:
        if not force and _cache.loaded_at and time.time() - _cache.loaded_at < TTL_SECONDS:
            return _cache
        try:
            _cache = await _load()
        except Exception as e:  # keep serving last good config
            log.error("config_load_failed", extra={"error": str(e)[:300]})
            if not _cache.loaded_at:
                _cache.loaded_at = time.time() - TTL_SECONDS + 10  # retry soon
        return _cache
