"""Scoring: price vs local median, distance, trust, freshness; weighted total."""
from __future__ import annotations

import math
import re
import statistics
from typing import Any

from .safety import clamp01

METRICS = ("relevance", "price", "trust", "freshness", "distance", "completeness")


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def local_median(prices: list[float]) -> float | None:
    ps = sorted(p for p in prices if p and p > 0)
    if len(ps) < 3:
        return statistics.median(ps) if ps else None
    # trim obvious outliers (accessories, wrong items) before the median
    q1, q3 = ps[len(ps) // 4], ps[(3 * len(ps)) // 4]
    iqr = q3 - q1
    kept = [p for p in ps if q1 - 1.5 * iqr <= p <= q3 + 1.5 * iqr] or ps
    return statistics.median(kept)


def price_score(price: float | None, median: float | None, budget: float | None) -> tuple[float, list[str]]:
    flags: list[str] = []
    if price is None or not median:
        return 0.5, flags
    ratio = price / median
    if ratio < 0.25:
        flags.append("suspiciously_cheap")
        s = 0.55
    else:
        s = 1.0 - (ratio - 0.5) * 0.8  # 0.5×median → 1.0, 1×median → 0.6, 1.5× → 0.2
    if budget and price > budget * 1.05:
        flags.append("over_budget")
        s *= 0.3
    return clamp01(s), flags


def distance_score(km: float | None, radius_km: float, ships: bool, llm_guess: float) -> float:
    if km is None:
        return 0.7 if ships else llm_guess
    if km <= 2:
        return 1.0
    if km >= radius_km:
        return 0.7 if ships else 0.0
    return clamp01(1 - (km - 2) / (radius_km - 2))


def total(metrics: dict[str, float], weights: dict[str, float]) -> int:
    wsum = sum(max(0.0, weights.get(k, 0.0)) for k in METRICS) or 1.0
    return round(100 * sum(max(0.0, weights.get(k, 0.0)) * metrics.get(k, 0.0) for k in METRICS) / wsum)


_norm = re.compile(r"[^a-z0-9؀-ۿ]+")


def dedupe(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge candidates with the same URL or same normalized title+price; keep the higher score."""
    seen: dict[str, dict[str, Any]] = {}
    for c in sorted(cands, key=lambda c: -c["score"]):
        keys = [c["url"], f"{_norm.sub(' ', (c.get('title') or '').lower()).strip()}|{c.get('price')}"]
        if any(k in seen for k in keys):
            continue
        for k in keys:
            seen[k] = c
    out = list({id(c): c for c in seen.values()}.values())
    return sorted(out, key=lambda c: -c["score"])
