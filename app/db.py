"""Minimal Supabase PostgREST client using the server-only secret key."""
from __future__ import annotations

from typing import Any

from .resilience import UpstreamError, client, guarded, raise_for_status
from .settings import settings


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    h = {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
        "Content-Type": "application/json",
    }
    if extra:
        h.update(extra)
    return h


def _url(path: str) -> str:
    if not settings.supabase_url:
        raise UpstreamError("supabase", "HOWTO_SUPABASE_URL not set", retryable=False)
    return f"{settings.supabase_url}/rest/v1/{path}"


async def select(table: str, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
    async def call() -> list[dict[str, Any]]:
        r = await client().get(_url(table), params=params or {"select": "*"}, headers=_headers())
        raise_for_status("supabase", r)
        return r.json()

    return await guarded("supabase", call, retries=2, timeout=8)


async def insert(table: str, rows: list[dict[str, Any]] | dict[str, Any], returning: bool = True) -> list[dict[str, Any]]:
    async def call() -> list[dict[str, Any]]:
        prefer = "return=representation" if returning else "return=minimal"
        r = await client().post(_url(table), json=rows, headers=_headers({"Prefer": prefer}))
        raise_for_status("supabase", r)
        return r.json() if returning else []

    return await guarded("supabase", call, retries=1, timeout=8)


async def upsert(table: str, rows: list[dict[str, Any]] | dict[str, Any], on_conflict: str) -> None:
    async def call() -> None:
        r = await client().post(
            _url(table),
            params={"on_conflict": on_conflict},
            json=rows,
            headers=_headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
        )
        raise_for_status("supabase", r)

    await guarded("supabase", call, retries=1, timeout=8)


async def delete(table: str, params: dict[str, str]) -> int:
    async def call() -> int:
        r = await client().delete(_url(table), params=params, headers=_headers({"Prefer": "count=exact"}))
        raise_for_status("supabase", r)
        rng = r.headers.get("content-range", "*/0")
        return int(rng.split("/")[-1] or 0) if rng.split("/")[-1].isdigit() else 0

    return await guarded("supabase", call, retries=1, timeout=8)


async def rpc(fn: str, args: dict[str, Any]) -> Any:
    async def call() -> Any:
        r = await client().post(_url(f"rpc/{fn}"), json=args, headers=_headers())
        raise_for_status("supabase", r)
        return r.json() if r.content else None

    return await guarded("supabase", call, retries=1, timeout=6)
