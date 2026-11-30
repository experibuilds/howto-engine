"""Run the scenario set against a deployed API.

Usage: HOWTO_API=https://howto-engine.vercel.app HOWTO_INTERNAL_API_KEY=... python evals/run_remote.py [--prefix pk-] [--ids a,b] [--pause 10]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).parent


def ask(base: str, key: str, q: str, send: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(f"{base}/v1/ask", data=json.dumps({"query": q, **(send or {})}).encode(),
                                 headers={"X-API-Key": key, "Content-Type": "application/json", "User-Agent": "howto-evals",
                                          "X-No-Cache": "1"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body or b"{}")
        except ValueError:
            return e.code, {"message": body[:200].decode(errors="replace")}
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {"message": str(e)[:200]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids")
    ap.add_argument("--prefix")
    ap.add_argument("--pause", type=float, default=10)
    a = ap.parse_args()
    base, key = os.environ.get("HOWTO_API", "https://howto-engine.vercel.app"), os.environ["HOWTO_INTERNAL_API_KEY"]
    sc = json.loads((HERE / "scenarios.json").read_text())
    if a.ids:
        sc = [s for s in sc if s["id"] in set(a.ids.split(","))]
    if a.prefix:
        sc = [s for s in sc if s["id"].startswith(a.prefix)]
    rows = []
    for i, s in enumerate(sc):
        t = time.time()
        code, d = ask(base, key, s["q"], s.get("send"))
        checks = {}
        if s.get("expect_clarify"):
            checks["clarify_or_answer"] = d.get("status") in ("clarify", "answer")
        else:
            checks["answered"] = d.get("status") == "answer"
            if s.get("region"):
                checks["region"] = d.get("region") == s["region"]
            if s.get("intent"):
                checks["intent"] = (d.get("intent") or {}).get("type") == s["intent"]
            if s.get("lang"):
                checks["lang"] = d.get("lang") == s["lang"]
        ok = all(checks.values())
        p = d.get("pick") or {}
        rows.append({"id": s["id"], "q": s["q"], "ok": ok, "http": code, "checks": checks, "status": d.get("status"),
                     "region": d.get("region"), "city": d.get("city"), "intent": (d.get("intent") or {}).get("type"), "lang": d.get("lang"),
                     "pick": p, "alternatives": d.get("alternatives"), "clarifying_question": d.get("clarifying_question"),
                     "median": d.get("local_median_price"), "sources": d.get("sources_checked"), "error": d.get("message"),
                     "ms": int((time.time() - t) * 1000)})
        bad = [k for k, v in checks.items() if not v]
        print(f"[{i + 1}/{len(sc)}] {'PASS' if ok else 'FAIL'} {s['id']} ({code}, {rows[-1]['ms']}ms) "
              f"{p.get('score', '')} {p.get('url', d.get('clarifying_question') or d.get('message') or '')} {('failed: ' + str(bad)) if bad else ''}", flush=True)
        if i < len(sc) - 1:
            time.sleep(a.pause)
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    path = out / f"remote-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)} passed · avg {sum(r['ms'] for r in rows) // max(1, len(rows))} ms · {path}")


if __name__ == "__main__":
    main()
