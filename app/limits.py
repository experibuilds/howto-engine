"""Rate limits and free-tier quota guards, backed by atomic Postgres counters.

If Supabase is down we fall back to an in-process limiter (per instance) instead of failing open completely.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict

from fastapi import HTTPException

from . import db
from .config import Config

log = logging.getLogger("howto")
_local: dict[str, list[float]] = defaultdict(list)


def _local_hit(key: str, window: int, limit: int) -> bool:
    now = time.time()
    q = [t for t in _local[key] if now - t < window]
    q.append(now)
    _local[key] = q
    if len(_local) > 20000:
        _local.clear()
    return len(q) <= limit


async def hit(key: str, window_seconds: int, limit: int) -> bool:
    try:
        res = await db.rpc("hit_limit", {"p_key": key, "p_window_seconds": window_seconds, "p_max": limit})
        return bool(res.get("allowed", True)) if isinstance(res, dict) else bool(res)
    except Exception as e:
        log.warning("limit_store_unavailable", extra={"error": str(e)[:120]})
        return _local_hit(key, window_seconds, limit)


_overrides: dict[str, tuple[float, int | None]] = {}


async def daily_limit_for(cfg: Config, subject: str) -> int:
    """Per-account override from `account_limits` (portal), else the free-plan default."""
    default = int(cfg.setting("queries_per_device_per_day", 4))
    hit_ = _overrides.get(subject)
    if hit_ and hit_[0] > time.time():
        return default if hit_[1] is None else hit_[1]
    value: int | None = None
    try:
        rows = await db.select("account_limits", {"select": "daily_queries", "subject": f"eq.{subject}"})
        value = int(rows[0]["daily_queries"]) if rows else None
    except Exception as e:
        log.warning("account_limit_lookup_failed", extra={"error": str(e)[:120]})
    _overrides[subject] = (time.time() + 60, value)
    if len(_overrides) > 20000:
        _overrides.clear()
    return default if value is None else value


async def enforce_request_limits(cfg: Config, subject: str, ip: str, internal: bool) -> None:
    if internal:
        return
    daily = await daily_limit_for(cfg, subject)
    if daily <= 0:
        raise HTTPException(429, "daily limit reached (account)", headers={"Retry-After": "3600"})
    checks = [
        (f"ip:{ip}", 60, int(cfg.setting("queries_per_ip_per_minute", 10))),
        (f"sub:{subject}", 86400, daily),
        ("global", 86400, int(cfg.setting("global_queries_per_day", 2000))),
    ]
    for key, window, limit in checks:
        if not await hit(key, window, limit):
            scope = {"ip": "too many requests", "sub": "daily limit reached (account)", "global": "service busy today"}[key.split(":")[0]]
            raise HTTPException(429, scope, headers={"Retry-After": str(min(window, 3600))})


async def take_quota(cfg: Config, provider: str) -> bool:
    """Counts one call; True if the provider still has free-tier budget in the rolling day."""
    quotas = cfg.setting("provider_daily_quota", {}) or {}
    limit = quotas.get(provider)
    if not limit:
        return True
    return await hit(f"quota:{provider}", 86400, int(limit))
