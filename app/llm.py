"""LLM calls with a provider/model fallback chain (from config) and strict JSON output."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from .config import Config
from .resilience import UpstreamError, client, guarded, raise_for_status
from .settings import settings

log = logging.getLogger("howto")

ENDPOINTS = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", lambda: settings.groq_api_key),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", lambda: settings.openrouter_api_key),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", lambda: settings.gemini_api_key),
}


@dataclass
class LLMResult:
    data: dict[str, Any]
    model: str
    tokens: int


def _parse_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        v = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)  # tolerate fenced / chatty output
        if not m:
            raise ValueError("no JSON object in model output")
        v = json.loads(m.group(0))
    if not isinstance(v, dict):
        raise ValueError("model output is not a JSON object")
    return v


async def complete_json(cfg: Config, role: str, system: str, user: str, max_tokens: int = 1500) -> LLMResult:
    errors: list[str] = []
    for m in cfg.models_for(role):
        provider, model = m["provider"], m["model"]
        if provider not in ENDPOINTS:
            continue
        url, key_fn = ENDPOINTS[provider]
        key = key_fn()
        if not key:
            continue

        async def call(url: str = url, key: str = key, model: str = model) -> LLMResult:
            body = {
                "model": model,
                "temperature": 0.1,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            }
            r = await client().post(url, json=body, headers={"Authorization": f"Bearer {key}"})
            if r.status_code in (413, 429):  # rate/size limit: don't wait, move to the next model at once
                raise UpstreamError(provider, f"HTTP {r.status_code} (limit)", r.status_code, retryable=False)
            raise_for_status(provider, r)
            d = r.json()
            content = d["choices"][0]["message"].get("content") or ""
            return LLMResult(_parse_json(content), f"{provider}/{model}", int(d.get("usage", {}).get("total_tokens", 0)))

        try:
            return await guarded(f"llm:{provider}:{model}", call, retries=0, timeout=22)
        except UpstreamError as e:
            errors.append(str(e)[:160])
            continue
    raise UpstreamError("llm", "all models failed: " + " | ".join(errors), retryable=False)
