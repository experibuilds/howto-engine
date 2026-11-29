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


async def enforce_request_limits(cfg: Config, subject: str, ip: str, internal: bool) -> None:
    if internal:
        return
    checks = [
        (f"ip:{ip}", 60, int(cfg.setting("queries_per_ip_per_minute", 10))),
        (f"sub:{subject}", 86400, int(cfg.setting("queries_per_device_per_day", 20))),
        ("global", 86400, int(cfg.setting("global_queries_per_day", 2000))),
    ]
    for key, window, limit in checks:
        if not await hit(key, window, limit):
            scope = key.split(":")[0]
            raise HTTPException(429, f"rate limit reached ({scope})", headers={"Retry-After": str(min(window, 3600))})


async def take_quota(cfg: Config, provider: str) -> bool:
    """Counts one call; True if the provider still has free-tier budget in the rolling day."""
    quotas = cfg.setting("provider_daily_quota", {}) or {}
    limit = quotas.get(provider)
    if not limit:
        return True
    return await hit(f"quota:{provider}", 86400, int(limit))
