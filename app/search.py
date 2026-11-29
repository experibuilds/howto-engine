"""Search providers.

Normal mode: every provider only sees whitelisted domains. Open-web mode (domains=[]): one country-scoped
search across the wider web, used only as a fallback. We never scrape sites directly.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlencode

from .resilience import UpstreamError, client, guarded, raise_for_status
from .settings import settings

log = logging.getLogger("howto")

COUNTRY = {"DE": ("germany", "Germany"), "PK": ("pakistan", "Pakistan")}


@dataclass
class Hit:
    provider: str
    title: str
    url: str
    text: str
    published: Optional[str] = None
    open_web: bool = False


def _bare(domain: str) -> str:
    return domain.split("/")[0]


async def tavily(query: str, domains: list[str], n: int, region: Optional[str] = None) -> list[Hit]:
    if not settings.tavily_api_key:
        return []
    body: dict[str, Any] = {"query": query, "max_results": n}
    if domains:
        body["include_domains"] = sorted({_bare(d) for d in domains})[:20]
    elif region in COUNTRY:
        body["country"] = COUNTRY[region][0]

    async def call() -> list[Hit]:
        r = await client().post("https://api.tavily.com/search", json=body,
                                headers={"Authorization": f"Bearer {settings.tavily_api_key}"})
        raise_for_status("tavily", r)
        return [Hit("tavily", x.get("title") or "", x["url"], (x.get("content") or "")[:900], x.get("published_date"), not domains)
                for x in r.json().get("results", [])]

    return await guarded("search:tavily", call, retries=1, timeout=15)


async def exa(query: str, domains: list[str], n: int, region: Optional[str] = None) -> list[Hit]:
    if not settings.exa_api_key:
        return []
    body: dict[str, Any] = {"query": query, "numResults": n, "contents": {"text": {"maxCharacters": 900}}}
    if domains:
        body["includeDomains"] = sorted({_bare(d) for d in domains})[:20]
    elif region in COUNTRY:
        body["userLocation"] = region

    async def call() -> list[Hit]:
        r = await client().post("https://api.exa.ai/search", json=body, headers={"x-api-key": settings.exa_api_key})
        raise_for_status("exa", r)
        return [Hit("exa", x.get("title") or "", x["url"], (x.get("text") or "")[:900], x.get("publishedDate"), not domains)
                for x in r.json().get("results", [])]

    return await guarded("search:exa", call, retries=1, timeout=15)


async def keenable(query: str, domains: list[str], n: int, region: Optional[str] = None) -> list[Hit]:
    if not settings.keenable_api_key:
        return []
    per_query = max(2, n // 2) if domains else n

    async def one(q: str) -> list[Hit]:
        async def call() -> list[Hit]:
            url = "https://api.keenable.ai/v1/search?" + urlencode({"query": q})
            r = await client().get(url, headers={"X-API-Key": settings.keenable_api_key})
            raise_for_status("keenable", r)
            return [Hit("keenable", x.get("title") or "", x["url"],
                        (x.get("snippet") or x.get("description") or "")[:900], x.get("acquired_at"), not domains)
                    for x in r.json().get("results", [])[:per_query]]

        return await guarded("search:keenable", call, retries=1, timeout=15)

    if domains:
        queries = [f"{query} site:{d}" for d in domains[:3]]
    else:
        queries = [f"{query} {COUNTRY.get(region or '', ('', ''))[1]}".strip()]
    results = await asyncio.gather(*(one(q) for q in queries), return_exceptions=True)
    hits: list[Hit] = []
    for r in results:
        if isinstance(r, list):
            hits += r
    if not hits and all(isinstance(r, Exception) for r in results):
        raise UpstreamError("keenable", "all searches failed")
    return hits


PROVIDERS: dict[str, Callable[..., Awaitable[list[Hit]]]] = {
    "keenable": keenable,
    "tavily": tavily,
    "exa": exa,
}


async def search_all(providers: list[str], query: str, domains: list[str], n: int,
                     region: Optional[str] = None) -> tuple[list[Hit], dict[str, Any]]:
    """Run providers in parallel; one failing never fails the request. domains=[] means open web (country-scoped)."""
    names = [p for p in providers if p in PROVIDERS]
    results = await asyncio.gather(*(PROVIDERS[p](query, domains, n, region) for p in names), return_exceptions=True)
    hits: list[Hit] = []
    report: dict[str, Any] = {}
    for name, r in zip(names, results):
        if isinstance(r, Exception):
            report[name] = f"error: {str(r)[:120]}"
        else:
            report[name] = len(r)
            hits += r
    return hits, report
