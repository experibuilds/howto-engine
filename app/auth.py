"""Authentication: Supabase JWT (app users, incl. anonymous sign-ins) or the internal API key (portal/evals)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

import jwt
from fastapi import Header, HTTPException, Request

from .config import get_config
from .resilience import client
from .settings import settings

log = logging.getLogger("howto")


@dataclass
class Principal:
    kind: str                 # "user" | "internal" | "public"
    user_id: Optional[str]
    device_id: Optional[str]
    is_anonymous: bool = False

    @property
    def subject(self) -> str:
        return self.user_id or self.device_id or "public"


_jwks: dict[str, Any] = {"keys": None, "at": 0.0}
_token_cache: dict[str, tuple[float, dict[str, Any]]] = {}


async def _jwks_keys() -> list[dict[str, Any]]:
    if _jwks["keys"] is None or time.time() - _jwks["at"] > 3600:
        r = await client().get(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json", timeout=5)
        r.raise_for_status()
        _jwks["keys"] = r.json().get("keys", [])
        _jwks["at"] = time.time()
    return _jwks["keys"]  # type: ignore[return-value]


async def _verify_jwt(token: str) -> dict[str, Any]:
    key_hash = hashlib.sha256(token.encode()).hexdigest()
    hit = _token_cache.get(key_hash)
    if hit and hit[0] > time.time():
        return hit[1]
    claims: dict[str, Any] | None = None
    try:
        header = jwt.get_unverified_header(token)
        for k in await _jwks_keys():
            if k.get("kid") == header.get("kid"):
                key = jwt.PyJWK(k).key
                claims = jwt.decode(token, key=key, algorithms=[header["alg"]], audience="authenticated")
                break
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token expired")
    except Exception as e:  # unknown alg / network: fall back to asking Supabase directly
        log.info("jwks_verify_fallback", extra={"error": str(e)[:120]})
    if claims is None:
        r = await client().get(
            f"{settings.supabase_url}/auth/v1/user",
            headers={"Authorization": f"Bearer {token}", "apikey": settings.supabase_publishable_key},
            timeout=6,
        )
        if r.status_code != 200:
            raise HTTPException(401, "invalid token")
        u = r.json()
        claims = {"sub": u["id"], "is_anonymous": u.get("is_anonymous", False), "exp": time.time() + 300}
    _token_cache[key_hash] = (min(float(claims.get("exp", 0)), time.time() + 300), claims)
    if len(_token_cache) > 5000:
        _token_cache.clear()
    return claims


async def principal(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id", max_length=80),
) -> Principal:
    if x_api_key and settings.internal_api_key and hmac.compare_digest(x_api_key, settings.internal_api_key):
        p = Principal("internal", None, x_device_id or "internal")
    elif authorization and authorization.lower().startswith("bearer "):
        claims = await _verify_jwt(authorization[7:].strip())
        p = Principal("user", claims["sub"], x_device_id, bool(claims.get("is_anonymous")))
    else:
        cfg = await get_config()
        if cfg.setting("require_auth", True):
            raise HTTPException(401, "missing credentials")
        p = Principal("public", None, x_device_id)
    request.state.principal = p
    return p
