# howto-engine

Backend API for **HowTo** — one best local answer (+2 alternatives) for anything you do for the first time, in Germany and Pakistan.

- Python · FastAPI · deployed on Vercel (fra1) · config, logs and limits in Supabase
- Docs: `/docs` (Swagger) and `/redoc`

## Pipeline (`app/pipeline.py`)
1. **Cache** — same normalized question → cached answer (TTL per intent group, from config)
2. **Understand** — LLM parses intent, item, budget, city, language + script; at most one clarifying question
3. **Route** — region + intent → whitelisted sources (Supabase `sources`)
4. **Search** — Keenable, Tavily, Exa in parallel, domain-restricted, quota-aware; one provider failing never fails the request
5. **Filter** — https + whitelist only, drop search/category pages, dedupe
6. **Extract** — LLM → one candidate per result; numbers in steps must quote their source or are removed
7. **Score** — local median price (outliers trimmed), distance (drops far listings unless they ship), trust (source + model), freshness, completeness; weights from config
8. **Answer** — pick + 2 alternatives in the user's language/script
9. **Log** — query, answers, feedback → Supabase; "I know better" links become *suggested* sources for the portal

## Endpoints
| Method | Path | Auth | |
|---|---|---|---|
| GET | `/v1/health` | – | status, config age, circuit breakers |
| GET | `/v1/config` | – | public server-driven app config (intents, texts, theme, flags) |
| POST | `/v1/ask` | Bearer / X-API-Key | the engine |
| POST | `/v1/feedback` | Bearer / X-API-Key | acted / found better / know better |
| DELETE | `/v1/me` | Bearer | delete my data (GDPR) |

## Safety & reliability
Supabase JWT (incl. anonymous sign-in) or internal key · per-IP/device/global rate limits + per-provider daily quotas (Postgres counters, local fallback) · timeouts, retries with backoff, circuit breakers, model fallback chain, provider fallback, last-good-config fallback · strict CORS, security headers, 16 KB body limit, input validation · untrusted web text never treated as instructions · JSON logs with request IDs · optional Sentry (`SENTRY_DSN`) · nightly retention purge (pg_cron).

## Env
`HOWTO_SUPABASE_URL`, `HOWTO_SUPABASE_SECRET_KEY`, `HOWTO_SUPABASE_PUBLISHABLE_KEY`, `HOWTO_INTERNAL_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `TAVILY_API_KEY`, `EXA_API_KEY`, `KEENABLE_API_KEY`, optional `GEMINI_API_KEY`, `SENTRY_DSN`, `HOWTO_ALLOWED_ORIGINS`, `HOWTO_ENV`.

## Dev
```bash
pip install -r requirements-dev.txt
pytest -q                                   # unit + API tests
uvicorn app.main:app --reload               # local API
python -m evals.run_evals --prefix pk-gov   # scenario evals (real APIs, uses free quota)
```
Database migrations: `supabase/migrations/`.
