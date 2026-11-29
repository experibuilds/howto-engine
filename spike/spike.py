"""HowTo engine spike: one query end-to-end on free tiers. Usage: python3 spike.py "query" [region]"""
import json, os, sys, time, urllib.request, urllib.parse, statistics, concurrent.futures as cf

UA = {"User-Agent": "howto-spike/0.1", "Content-Type": "application/json"}
SOURCES = {
  "DE": {"buy": ["kleinanzeigen.de", "idealo.de", "check24.de", "rebuy.de", "backmarket.de"],
         "howto": ["gutefrage.net", "reddit.com/r/germany", "bund.de", "service.berlin.de", "verbraucherzentrale.de"],
         "business": ["existenzgruender.de", "gruenderplattform.de", "ihk.de", "bmwk.de", "reddit.com/r/Finanzen", "gruenderszene.de"]},
  "PK": {"buy": ["olx.com.pk", "daraz.pk", "pakwheels.com", "zameen.com", "priceoye.pk"],
         "howto": ["reddit.com/r/pakistan", "reddit.com/r/karachi", "gov.pk", "nadra.gov.pk"],
         "business": ["smeda.org", "secp.gov.pk", "fbr.gov.pk", "reddit.com/r/pakistan", "propakistani.pk", "dawn.com"]},
}
WEIGHTS = {"relevance": .30, "price": .25, "trust": .15, "freshness": .10, "distance": .10, "completeness": .10}

def http(url, body=None, headers=None, timeout=40):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def llm(system, user, max_tokens=1500):
    chain = [("https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"], "openai/gpt-oss-120b"),
             ("https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"], "openai/gpt-oss-20b"),
             ("https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"], "openrouter/free")]
    last = None
    for url, key, model in chain:
        try:
            d = http(url, {"model": model, "temperature": 0.1, "max_tokens": max_tokens,
                           "response_format": {"type": "json_object"},
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                     {"Authorization": f"Bearer {key}"})
            return json.loads(d["choices"][0]["message"]["content"]), model, d.get("usage", {})
        except Exception as e:
            last = e
    raise last

def tavily(q, domains):
    d = http("https://api.tavily.com/search", {"query": q, "max_results": 8, "include_domains": domains},
             {"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"})
    return [{"src": "tavily", "title": r["title"], "url": r["url"], "text": r.get("content", "")[:700]} for r in d["results"]]

def exa(q, domains):
    d = http("https://api.exa.ai/search", {"query": q, "numResults": 8, "includeDomains": domains,
             "contents": {"text": {"maxCharacters": 700}}}, {"x-api-key": os.environ["EXA_API_KEY"]})
    return [{"src": "exa", "title": r.get("title") or "", "url": r["url"], "text": (r.get("text") or "")[:700],
             "date": r.get("publishedDate")} for r in d["results"]]

def keenable(q, domains):
    out = []
    for dom in domains[:2]:
        u = "https://api.keenable.ai/v1/search?" + urllib.parse.urlencode({"query": f"{q} site:{dom}"})
        d = http(u, headers={"X-API-Key": os.environ["KEENABLE_API_KEY"]})
        out += [{"src": "keenable", "title": r["title"], "url": r["url"], "text": (r.get("snippet") or r.get("description") or "")[:700]} for r in d["results"][:5]]
    return out

def main(query, region_hint=None):
    t0 = time.time(); timings = {}
    intent, m1, u1 = llm(
        "Parse a user's first-time request. Return JSON: {type: buy|sell|rent|lend|borrow|go|learn|get_done|start_business, "
        "item, budget_amount (number|null), currency, city, region: DE|PK, search_queries: [3 short queries in the "
        "local language best for local marketplaces/forums], clarifying_question: string|null}", query)
    timings["intent"] = round(time.time() - t0, 2)
    region = region_hint or intent.get("region", "DE")
    t = intent.get("type"); kind = "buy" if t in ("buy", "sell", "rent", "borrow", "lend") else "business" if t == "start_business" else "howto"
    domains = SOURCES[region][kind]
    t1 = time.time(); cands, errors = [], {}
    q = intent["search_queries"][0]
    with cf.ThreadPoolExecutor() as ex:
        futs = {ex.submit(f, q, domains): f.__name__ for f in (tavily, exa, keenable)}
        for f in cf.as_completed(futs):
            try: cands += f.result()
            except Exception as e: errors[futs[f]] = str(e)[:120]
    seen, uniq = set(), []
    for c in cands:
        if c["url"] not in seen: seen.add(c["url"]); uniq.append(c)
    timings["retrieval"] = round(time.time() - t1, 2)
    t2 = time.time()
    ext, m2, u2 = llm(
        "You extract decision candidates from search results for the user's need. Return JSON {candidates:[{idx, "
        "title, price (number|null), currency, location, posted (text|null), relevance 0-1, trust 0-1, freshness 0-1, "
        "distance 0-1 (1=same city), completeness 0-1, steps (list, for how-to/business: concrete steps incl. registration, costs, timeline), why (one short sentence in the "
        "user's language)}]}. Skip irrelevant results. Max 10 candidates.",
        json.dumps({"need": query, "intent": intent,
                    "results": [{"idx": i, "title": c["title"], "url": c["url"], "text": c["text"]} for i, c in enumerate(uniq[:24])]},
                   ensure_ascii=False), max_tokens=3000)
    timings["extract"] = round(time.time() - t2, 2)
    cs = ext.get("candidates", [])
    prices = [c["price"] for c in cs if isinstance(c.get("price"), (int, float)) and c["price"] > 0]
    med = statistics.median(prices) if prices else None
    budget = intent.get("budget_amount")
    for c in cs:
        p = c.get("price")
        if med and isinstance(p, (int, float)) and p > 0:
            ps = max(0, min(1, 1 - (p - med) / med * 0.8))
            if budget and p > budget: ps *= 0.3
        else:
            ps = 0.5
        c["price_score"] = round(ps, 2)
        c["score"] = round(100 * sum(WEIGHTS[k] * (ps if k == "price" else float(c.get(k) or 0)) for k in WEIGHTS))
        i = c.get("idx")
        c["url"] = uniq[i]["url"] if isinstance(i, int) and i < len(uniq) else None
    cs.sort(key=lambda c: -c["score"])
    print(json.dumps({"query": query, "region": region, "intent": intent, "sources": domains,
                      "results_found": len(uniq), "by_source": {s: sum(1 for c in uniq if c["src"] == s) for s in ("tavily", "exa", "keenable")},
                      "errors": errors, "local_median_price": med,
                      "top_pick": cs[0] if cs else None, "alternatives": cs[1:3],
                      "models": [m1, m2], "tokens": (u1.get("total_tokens", 0) + u2.get("total_tokens", 0)),
                      "timings_s": {**timings, "total": round(time.time() - t0, 2)}}, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
