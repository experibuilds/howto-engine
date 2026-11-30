"""HowTo engine API — FastAPI app (Swagger at /docs, ReDoc at /redoc)."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, observability, pipeline
from .auth import Principal, principal
from .config import get_config
from .limits import charge, enforce_request_limits
from .resilience import UpstreamError, breaker_states, close_client
from .safety import domain_of, is_safe_url
from .schemas import AskRequest, AskResponse, ErrorResponse, FeedbackRequest, FeedbackResponse
from .settings import settings

observability.setup()
log = logging.getLogger("howto")
MAX_BODY_BYTES = 16 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_client()


app = FastAPI(
    title="HowTo Engine",
    version=settings.version,
    description=(
        "One best local answer for anything you do for the first time — buy, sell, rent, borrow, government paperwork, "
        "legal help, starting or selling a business — in Germany and Pakistan.\n\n"
        "**Auth:** `Authorization: Bearer <Supabase access token>` (app users, anonymous sign-in supported) or "
        "`X-API-Key` (internal). Send `X-Device-Id` from the app for per-device limits."
    ),
    lifespan=lifespan,
    responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Device-Id"],
    max_age=600,
)


@app.middleware("http")
async def envelope(request: Request, call_next: Any) -> Any:
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    rid = "".join(ch for ch in rid if ch.isalnum() or ch in "-_")[:40] or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    token = observability.request_id_var.set(rid)
    started = time.perf_counter()
    try:
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
            return _error(request, 413, "payload_too_large", "Request body too large.")
        response = await call_next(request)
    finally:
        observability.request_id_var.reset(token)
    ms = int((time.perf_counter() - started) * 1000)
    response.headers.update({
        "X-Request-Id": rid,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
        "Cache-Control": "no-store",
    })
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi")):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    log.info("request", extra={"method": request.method, "path": request.url.path, "status": response.status_code, "ms": ms})
    return response


def _error(request: Request, status: int, code: str, message: str, headers: Optional[dict[str, str]] = None) -> JSONResponse:
    rid = getattr(request.state, "request_id", "-")
    return JSONResponse(ErrorResponse(request_id=rid, error=code, message=message).model_dump(), status_code=status, headers=headers)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 413: "payload_too_large", 429: "rate_limited"}.get(exc.status_code, "error")
    return _error(request, exc.status_code, code, str(exc.detail), getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    msg = "; ".join(f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors())[:400]
    return _error(request, 422, "invalid_request", msg)


@app.exception_handler(UpstreamError)
async def upstream_error(request: Request, exc: UpstreamError) -> JSONResponse:
    log.error("upstream_error", extra={"dependency": exc.dependency, "error": str(exc)[:300]})
    if exc.dependency == "quota":
        return _error(request, 503, "busy", "HowTo is very busy today. Please try again later.", {"Retry-After": "3600"})
    return _error(request, 503, "temporarily_unavailable", "We couldn't reach our sources right now. Please try again in a minute.",
                  {"Retry-After": "30"})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled_error")
    if settings.sentry_dsn:
        import sentry_sdk
        sentry_sdk.capture_exception(exc)
    return _error(request, 500, "internal_error", "Something went wrong on our side.")


# ───────────────────────── routes ─────────────────────────

@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/v1/health", tags=["meta"], summary="Liveness + dependency status")
async def health() -> dict[str, Any]:
    cfg = await get_config()
    return {
        "status": "ok" if not cfg.from_defaults else "degraded",
        "version": settings.version,
        "environment": settings.environment,
        "config_loaded": not cfg.from_defaults,
        "config_age_s": int(time.time() - cfg.loaded_at) if cfg.loaded_at else None,
        "sources": len(cfg.sources),
        "breakers": breaker_states(),
        "maintenance": bool(cfg.setting("maintenance_mode", False)),
    }


@app.get("/v1/config", tags=["app"], summary="Public, server-driven app config (no auth)")
async def public_config(lang: str = "en") -> dict[str, Any]:
    cfg = await get_config()
    flags = {k: v for k, v in cfg.settings.items() if k in (
        "show_alternatives", "feedback_enabled", "urdu_script_enabled", "maintenance_mode", "require_source_for_numbers")}
    return {
        "regions": [{"code": r["code"], "name": r["name"], "currency": r["currency"], "langs": r["langs"]} for r in cfg.regions.values()],
        "cities": [{"region": c["region"], "name": c["name"]} for c in cfg.cities],
        "intents": [{"key": k, "label": v["label"].get(lang) or v["label"].get("en")} for k, v in cfg.intents.items()],
        "ui_texts": cfg.ui_texts.get(lang) or cfg.ui_texts.get("en", {}),
        "theme": cfg.theme,
        "flags": flags,
    }


@app.post("/v1/ask", tags=["engine"], response_model=AskResponse, summary="Ask HowTo: one best local answer + 2 alternatives")
async def ask(req: AskRequest, request: Request, who: Principal = Depends(principal)) -> AskResponse:
    cfg = await get_config()
    if cfg.setting("maintenance_mode", False) and who.kind != "internal":
        raise HTTPException(503, "maintenance")
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    await enforce_request_limits(cfg, who.subject, ip, who.kind == "internal")
    no_cache = who.kind == "internal" and request.headers.get("x-no-cache") == "1"
    resp = await pipeline.run(cfg, req, request_id=request.state.request_id, subject=who.subject,
                              user_id=who.user_id, device_id=who.device_id, use_cache=not no_cache)
    if who.kind != "internal" and resp.status == "answer" and not resp.cached:
        await charge(who.subject)
    return resp


@app.post("/v1/feedback", tags=["engine"], response_model=FeedbackResponse, summary="Record 'I went with it' / 'I know better'")
async def feedback(fb: FeedbackRequest, request: Request, who: Principal = Depends(principal)) -> FeedbackResponse:
    cfg = await get_config()
    if not cfg.setting("feedback_enabled", True):
        raise HTTPException(403, "feedback disabled")
    ip = (request.headers.get("x-forwarded-for") or "?").split(",")[0].strip()
    from .limits import hit
    if who.kind != "internal" and not await hit(f"fb:{who.subject}:{ip}", 3600, 30):
        raise HTTPException(429, "too much feedback")
    q = await db.select("queries", {"select": "id,region,user_id,device_id", "id": f"eq.{fb.query_id}"})
    if not q:
        raise HTTPException(404, "unknown query")
    owner = q[0]
    if who.kind != "internal" and not ((who.user_id and owner.get("user_id") == who.user_id) or (who.device_id and owner.get("device_id") == who.device_id)):
        raise HTTPException(403, "not your query")
    answer_id = None
    if fb.rank:
        a = await db.select("answers", {"select": "id", "query_id": f"eq.{fb.query_id}", "rank": f"eq.{fb.rank}"})
        answer_id = a[0]["id"] if a else None
    better = str(fb.better_url) if fb.better_url else None
    rows = await db.insert("feedback", {"query_id": str(fb.query_id), "answer_id": answer_id, "kind": fb.kind,
                                        "better_url": better, "note": fb.note, "device_id": who.device_id})
    suggested = None
    if better and is_safe_url(better):
        dom = domain_of(better)
        region = owner.get("region") or "DE"
        if dom and cfg.trust_for_domain(region, dom) is None:
            try:
                await db.insert("sources", {"region": region, "domain": dom, "name": dom, "groups": ["howto"], "kind": "directory",
                                            "trust": 0.5, "status": "suggested", "suggested_by_feedback": rows[0]["id"],
                                            "note": "suggested by a user via 'I know better'"}, returning=False)
                suggested = dom
            except UpstreamError:
                pass  # already suggested (unique region+domain)
    return FeedbackResponse(ok=True, suggested_source=suggested)


@app.get("/v1/_debug/error", include_in_schema=False)
async def debug_error(who: Principal = Depends(principal)) -> None:
    """Internal-only: raise an error to verify Sentry wiring."""
    if who.kind != "internal":
        raise HTTPException(404, "not found")
    raise RuntimeError("Sentry test error from howto-engine")


@app.delete("/v1/me", tags=["privacy"], summary="Delete my stored queries, answers and feedback (GDPR)")
async def delete_me(who: Principal = Depends(principal)) -> dict[str, Any]:
    if who.kind != "user":
        raise HTTPException(401, "sign in (anonymous is fine) to delete your data")
    deleted = 0
    if who.user_id:
        deleted += await db.delete("queries", {"user_id": f"eq.{who.user_id}"})
    if who.device_id:
        deleted += await db.delete("queries", {"device_id": f"eq.{who.device_id}"})
    return {"ok": True, "deleted_queries": deleted}
