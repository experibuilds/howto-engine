"""Input/output hygiene: URL allowlist, listing-page detection, text cleaning."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

_CTRL = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f​-‏‪-‮⁦-⁩]")

# URL path patterns that are search/category pages rather than one listing or one page.
LISTING_PATTERNS = [
    re.compile(p) for p in (
        r"kleinanzeigen\.de/s-(?!anzeige/)",       # /s-berlin/fahrrad/k0l3331 is a search page
        r"ebay\.de/(sch|b)/",
        r"olx\.com\.pk/(?!item/)[^/]+/?(q-|$)",
        r"daraz\.pk/catalog/",
        r"zameen\.com/(Rentals|Homes|Plots|Commercial|Rentals_[A-Za-z_]+)/",  # zameen detail pages live under /Property/
        r"pakwheels\.com/used-(cars|bikes)/search/",
        r"immobilienscout24\.de/Suche/",
        r"wg-gesucht\.de/wg-zimmer-in-[^/]+\.\d+\.0\.1\.\d+\.html",
        r"/search\?",
        r"/suche\b",
        r"[?&](q|query|keywords)=",
    )
]


def clean_text(s: str | None, limit: int = 900) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = _CTRL.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def domain_of(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def is_safe_url(url: str) -> bool:
    try:
        p = urlparse(url)
    except ValueError:
        return False
    return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password


def allowed(url: str, whitelist: list[str]) -> bool:
    """URL must be https and on a whitelisted domain (path-scoped entries like reddit.com/r/x match by prefix)."""
    if not is_safe_url(url):
        return False
    host = domain_of(url)
    path = urlparse(url).path.lower()
    for entry in whitelist:
        d, _, prefix = entry.lower().partition("/")
        if host == d or host.endswith("." + d):
            if not prefix or path.startswith("/" + prefix):
                return True
    return False


def is_listing_page(url: str) -> bool:
    return any(p.search(url) for p in LISTING_PATTERNS)


def clamp01(v: object, default: float = 0.5) -> float:
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, f))


def to_number(v: object) -> float | None:
    if isinstance(v, (int, float)) and v == v and v >= 0:
        return float(v)
    if isinstance(v, str):
        digits = re.sub(r"[^\d.]", "", v.replace(",", ""))
        try:
            f = float(digits)
            return f if f >= 0 else None
        except ValueError:
            return None
    return None
