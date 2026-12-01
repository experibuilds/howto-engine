from app.config import Config
from app.pipeline import _verified_steps, cache_key
from app.rank import dedupe, distance_score, local_median, price_score, total
from app.safety import allowed, clean_text, domain_of, is_listing_page, to_number
from app.schemas import AskRequest

WL = ["kleinanzeigen.de", "reddit.com/r/germany", "olx.com.pk"]


def test_allowed_whitelist_and_paths():
    assert allowed("https://www.kleinanzeigen.de/s-anzeige/fahrrad/123", WL)
    assert allowed("https://reddit.com/r/germany/comments/x", WL)
    assert not allowed("https://reddit.com/r/other/comments/x", WL)
    assert not allowed("http://kleinanzeigen.de/s-anzeige/1", WL)          # https only
    assert not allowed("https://kleinanzeigen.de.evil.com/x", WL)
    assert not allowed("https://user:pw@olx.com.pk/item/1", WL)


def test_listing_pages_detected():
    assert is_listing_page("https://kleinanzeigen.de/s-berlin/fahrrad/k0l3331")
    assert not is_listing_page("https://kleinanzeigen.de/s-anzeige/fahrrad-28/123-217-3331")
    assert is_listing_page("https://www.olx.com.pk/karachi_g4060673/q-iphone-13")
    assert not is_listing_page("https://www.olx.com.pk/item/apple-iphone-13-iid-1120868136")
    assert is_listing_page("https://zameen.com/Rentals_Flats_Apartments/2bed-rent/Karachi_North_Karachi-282.html")
    assert not is_listing_page("https://www.zameen.com/Property/karachi_north_karachi_2_bed_flat-12345-1-1.html")
    assert is_listing_page("https://www.pakwheels.com/used-cars/search/-/mk_toyota/")


def test_clean_and_numbers():
    assert clean_text("a‮b\u0000  c") == "ab c"
    assert to_number("Rs 64,000") == 64000
    assert to_number("€ 45") == 45
    assert to_number(-3) is None
    assert domain_of("https://www.daraz.pk/x") == "daraz.pk"


def test_median_trims_outliers():
    assert local_median([45, 120, 150, 180, 200, 5000]) == 150  # 5000 dropped as outlier


def test_price_score_shapes():
    s_half, _ = price_score(50, 100, None)
    s_med, _ = price_score(100, 100, None)
    s_cheap, f = price_score(10, 100, None)
    s_over, f2 = price_score(150, 100, 120)
    assert s_half == 1.0 and abs(s_med - 0.6) < 1e-9
    assert "suspiciously_cheap" in f and s_cheap < s_half
    assert "over_budget" in f2 and s_over < 0.1
    assert price_score(None, 100, None)[0] == 0.5


def test_distance_and_total():
    assert distance_score(1, 30, False, 0.2) == 1.0
    assert distance_score(50, 30, False, 0.9) == 0.0
    assert distance_score(50, 30, True, 0.9) == 0.7
    assert distance_score(None, 30, False, 0.8) == 0.8
    w = {"relevance": 1, "price": 0, "trust": 0, "freshness": 0, "distance": 0, "completeness": 0}
    assert total({"relevance": 0.9}, w) == 90


def test_dedupe_keeps_best():
    c = [{"url": "a", "title": "Bike 28", "price": 45, "score": 80}, {"url": "b", "title": "bike 28!", "price": 45, "score": 90},
         {"url": "a", "title": "x", "price": 1, "score": 10}]
    out = dedupe(c)
    assert [x["url"] for x in out] == ["b", "a"] or [x["url"] for x in out][0] == "b"


def test_steps_drop_unverified_numbers():
    src = "Die Gebühr beträgt 26 Euro laut Amt."
    steps = [{"text": "Termin buchen", "quote": None}, {"text": "Gebühr 26 Euro zahlen", "quote": "Die Gebühr beträgt 26 Euro"},
             {"text": "Fee is PKR 5000", "quote": None}]
    out = _verified_steps(steps, src, True)
    assert out[0] == "Termin buchen" and "26" in out[1] and "5000" not in out[2]


def test_weights_resolution_and_city():
    cfg = Config(weights=[{"region": None, "intent": None, "weights": {"price": 0.25}},
                          {"region": None, "intent": "legal", "weights": {"price": 0.05}}],
                 cities=[{"region": "PK", "name": "Karachi", "aliases": ["KHI"], "lat": 24.8, "lng": 67.0}])
    assert cfg.weights_for("DE", "legal")["price"] == 0.05
    assert cfg.weights_for("DE", "sell")["price"] == 0.25
    assert cfg.city("PK", "khi")["name"] == "Karachi"


def test_cache_key_normalizes():
    a = cache_key(AskRequest(query="Used  Bike Berlin"))
    b = cache_key(AskRequest(query="used bike berlin"))
    assert a == b


# ── B1: language must never decide the country ──
from app.pipeline import convert_budget, resolve_region, written_currency  # noqa: E402

_CFG = Config(regions={"DE": {"code": "DE", "currency": "EUR"}, "PK": {"code": "PK", "currency": "PKR"}},
              cities=[{"region": "PK", "name": "Karachi", "aliases": ["KHI"], "lat": 24.8, "lng": 67.0},
                      {"region": "DE", "name": "Berlin", "aliases": [], "lat": 52.5, "lng": 13.4}])


def test_request_region_beats_language_and_city():
    for lang in ("en", "de", "ur", "roman_ur"):
        req = AskRequest(query="Berlin mein purani cycle chahiye", region="DE", lang=lang)
        assert resolve_region(_CFG, req, {"region": "PK", "lang": lang}) == ("DE", "request")
        req = AskRequest(query="purani cycle chahiye Karachi", region="DE", lang=lang)
        assert resolve_region(_CFG, req, {"region": "PK", "city": "Karachi"}) == ("DE", "request")


def test_no_region_language_is_ignored():
    req = AskRequest(query="mujhe purani cycle chahiye")
    assert resolve_region(_CFG, req, {"region": "PK", "lang": "roman_ur"}) == ("DE", "default")
    req = AskRequest(query="purani cycle chahiye 20 hazar rupay")
    assert resolve_region(_CFG, req, {"lang": "roman_ur"}) == ("PK", "currency")
    req = AskRequest(query="cycle chahiye KHI")
    assert resolve_region(_CFG, req, {"city": "KHI"}) == ("PK", "city")


def test_written_currency_and_conversion():
    assert written_currency("bike max 1 lakh") == "PKR"
    assert written_currency("Fahrrad bis 200 €") == "EUR"
    assert written_currency("mujhe cycle chahiye") is None
    assert written_currency("200 euro or 60000 rupees") is None
    assert convert_budget(_CFG, 100000, "PKR", "EUR") == round(100000 / 320, 2)
    assert convert_budget(_CFG, 200, "EUR", "EUR") == 200
    assert convert_budget(Config(), 10, "USD", "EUR") is None


def test_refine_normalises_llm_output():
    from app.refine import _norm
    qs = _norm([
        {"id": "Budget!", "question": "Budget?", "options": ["< €100", "€100–200", "€100–200", 300]},
        {"id": "x", "question": "Only one", "options": ["a"]},
        {"question": "", "options": ["a", "b"]},
        {"id": "cond", "question": "Condition?", "options": ["new", "used", "any", "a", "b", "c"]},
        {"id": "extra", "question": "4th", "options": ["a", "b"]},
    ])
    assert [q["id"] for q in qs] == ["budget", "cond", "extra"]
    assert qs[0]["options"] == ["< €100", "€100–200", "300"]
    assert len(qs[1]["options"]) == 5
    assert _norm("nope") == []


def test_log_query_keeps_line_without_trace_column(monkeypatch):
    """Before migration 0010 the trace column is missing: the question must still be logged."""
    import asyncio

    from app import db, pipeline

    calls = []

    async def fake_insert(table, row, returning=True):
        calls.append(dict(row))
        if "trace" in row:
            raise RuntimeError("column queries.trace does not exist")
        return [{"id": "q1"}]

    monkeypatch.setattr(db, "insert", fake_insert)
    req = AskRequest(query="used bike berlin")
    qid = asyncio.run(pipeline._log_query(req, "DE", "Berlin", "en", {}, None, [], 0, [], 0, 10, None, None, None,
                                          trace={"status": "answer"}))
    assert qid == "q1" and len(calls) == 2 and "trace" not in calls[1]


def test_log_failure_records_status(monkeypatch):
    import asyncio

    from app import db, pipeline

    rows = []

    async def fake_insert(table, row, returning=True):
        rows.append(row)
        return [{"id": "q2"}]

    monkeypatch.setattr(db, "insert", fake_insert)
    asyncio.run(pipeline.log_failure(AskRequest(query="anmeldung"), "quota", 120, None, "dev1"))
    assert rows[0]["error"] == "failed:quota" and rows[0]["trace"]["status"] == "failed"
