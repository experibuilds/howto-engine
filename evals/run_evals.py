"""Scenario evals: run the real pipeline on many first-time needs and score the outcome.

Usage:  python -m evals.run_evals [--ids a,b] [--prefix pk-gov] [--limit 20] [--pause 20]
Needs the same env vars as the API. Writes evals/results/<timestamp>.json and prints a summary.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import time
import uuid

from app.config import get_config
from app.pipeline import run
from app.resilience import UpstreamError, close_client
from app.safety import allowed
from app.schemas import AskRequest

HERE = pathlib.Path(__file__).parent


def check(sc: dict, resp: dict, cfg) -> dict:
    checks: dict[str, bool] = {}
    if sc.get("expect_clarify"):
        checks["clarified_or_answered"] = resp["status"] in ("clarify", "answer")
        return checks
    checks["answered"] = resp["status"] == "answer"
    if sc.get("region"):
        checks["region"] = resp["region"] == sc["region"]
    if sc.get("intent") and resp.get("intent"):
        checks["intent"] = resp["intent"]["type"] == sc["intent"]
    if sc.get("lang"):
        checks["lang"] = resp["lang"] == sc["lang"]
    if resp.get("pick"):
        doms = [s["domain"] for s in cfg.sources if s["region"] == resp["region"]]
        checks["pick_whitelisted"] = allowed(resp["pick"]["url"], doms)
        checks["pick_has_why"] = bool(resp["pick"]["why"])
    return checks


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids")
    ap.add_argument("--prefix")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--pause", type=float, default=15.0, help="seconds between scenarios (free-tier TPM)")
    a = ap.parse_args()

    scenarios = json.loads((HERE / "scenarios.json").read_text())
    if a.ids:
        want = set(a.ids.split(","))
        scenarios = [s for s in scenarios if s["id"] in want]
    if a.prefix:
        scenarios = [s for s in scenarios if s["id"].startswith(a.prefix)]
    if a.limit:
        scenarios = scenarios[: a.limit]

    cfg = await get_config(force=True)
    results = []
    for i, sc in enumerate(scenarios):
        t = time.time()
        try:
            resp = (await run(cfg, AskRequest(query=sc["q"], **sc.get("send", {})), request_id=f"eval-{uuid.uuid4().hex[:8]}",
                              subject="eval", user_id=None, device_id="eval")).model_dump(mode="json")
            err = None
        except UpstreamError as e:
            resp, err = {"status": "error"}, str(e)[:200]
        checks = check(sc, resp, cfg) if not err else {"no_error": False}
        ok = all(checks.values())
        pick = resp.get("pick") or {}
        results.append({"id": sc["id"], "ok": ok, "checks": checks, "error": err, "status": resp.get("status"),
                        "region": resp.get("region"), "intent": (resp.get("intent") or {}).get("type"), "lang": resp.get("lang"),
                        "pick": {k: pick.get(k) for k in ("title", "url", "price", "currency", "location", "score", "why", "steps")},
                        "alternatives": [x.get("url") for x in resp.get("alternatives") or []],
                        "clarifying_question": resp.get("clarifying_question"), "sources": resp.get("sources_checked"),
                        "ms": int((time.time() - t) * 1000)})
        mark = "PASS" if ok else "FAIL"
        print(f"[{i + 1}/{len(scenarios)}] {mark} {sc['id']}: {resp.get('status')} {pick.get('score', '')} {pick.get('url', err or '')}")
        failed = [k for k, v in checks.items() if not v]
        if failed:
            print(f"      failed: {failed}")
        if i < len(scenarios) - 1:
            await asyncio.sleep(a.pause)

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1))
    passed = sum(r["ok"] for r in results)
    print(f"\n{passed}/{len(results)} passed · avg {sum(r['ms'] for r in results) // max(1, len(results))} ms · {path}")
    await close_client()


if __name__ == "__main__":
    asyncio.run(main())
