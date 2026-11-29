"""Search providers. Every provider only sees whitelisted domains; we never scrape sites directly."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable
from urllib.parse import urlencode

from .resilience import UpstreamError, client, guarded, raise_for_status
from .settings import settings

log = logging.getLogger("howto")


@dataclass
class Hit:
    provider: str
    title: str
    url: str
    text: str
    published: str | None = None


def _bare(domain: str) -> str:
    return domain.split("/")[0]


async def tavily(query: str, domains: list[str], n: int) -> list[Hit]:
    if not settings.tavily_api_key:
        return []

    async def call() -> list[Hit]:
        r = await client().post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": n, "include_domains": sorted({_bare(d) for d in domains})[:20]},
            headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
        )
        raise_for_status("tavily", r)
        return [Hit("tavily", x.get("title") or "", x["url"], (x.get("content") or "")[:900], x.get("published_date"))
                for x in r.json().get("results", [])]

    return await guarded("search:tavily", call, retries=1, timeout=15)


async def exa(query: str, domains: list[str], n: int) -> list[Hit]:
    if not settings.exa_api_key:
        return []

    async def call() -> list[Hit]:
        r = await client().post(
            "https://api.exa.ai/search",
            json={"query": query, "numResults": n, "includeDomains": sorted({_bare(d) for d in domains})[:20],
                  "contents": {"text": {"maxCharacters": 900}}},
            headers={"x-api-key": settings.exa_api_key},
        )
        raise_for_status("exa", r)
        return [Hit("exa", x.get("title") or "", x["url"], (x.get("text") or "")[:900], x.get("publishedDate"))
                for x in r.json().get("results", [])]

    return await guarded("search:exa", call, retries=1, timeout=15)


async def keenable(query: str, domains: list[str], n: int) -> list[Hit]:
    if not settings.keenable_api_key:
        return []

    async def one(domain: str) -> list[Hit]:
        async def call() -> list[Hit]:
            url = "https://api.keenable.ai/v1/search?" + urlencode({"query": f"{query} site:{domain}"})
            r = await client().get(url, headers={"X-API-Key": settings.keenable_api_key})
            raise_for_status("keenable", r)
            return [Hit("keenable", x.get("title") or "", x["url"],
                        (x.get("snippet") or x.get("description") or "")[:900], x.get("acquired_at"))
                    for x in r.json().get("results", [])[:n]]

        return await guarded("search:keenable", call, retries=1, timeout=15)

    per_domain = max(2, n // 2)
    n = per_domain
    results = await asyncio.gather(*(one(d) for d in domains[:3]), return_exceptions=True)
    hits: list[Hit] = []
    for r in results:
        if isinstance(r, list):
            hits += r
    if not hits and all(isinstance(r, Exception) for r in results):
        raise UpstreamError("keenable", "all domain searches failed")
    return hits


PROVIDERS: dict[str, Callable[[str, list[str], int], Awaitable[list[Hit]]]] = {
    "keenable": keenable,
    "tavily": tavily,
    "exa": exa,
}


async def search_all(providers: list[str], query: str, domains: list[str], n: int) -> tuple[list[Hit], dict[str, Any]]:
    """Run providers in parallel; one failing never fails the request."""
    names = [p for p in providers if p in PROVIDERS]
    results = await asyncio.gather(*(PROVIDERS[p](query, domains, n) for p in names), return_exceptions=True)
    hits: list[Hit] = []
    report: dict[str, Any] = {}
    for name, r in zip(names, results):
        if isinstance(r, Exception):
            report[name] = f"error: {str(r)[:120]}"
        else:
            report[name] = len(r)
            hits += r
    return hits, report
