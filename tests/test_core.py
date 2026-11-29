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
