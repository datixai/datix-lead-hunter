"""Google Maps source (opt-in). Drives a real Chromium through Playwright,
searches "<query>" around a point and reads the result list.

Read this before using it:
- Automated access to Google Maps is against Google's Terms of Service.
  You must pass --accept-google-tos to plan a job, and you carry that risk.
- The browser identifies as itself. No proxy rotation, no CAPTCHA solving,
  no fingerprint tricks. If Google shows an "unusual traffic" page we wait,
  try once more, and then mark the task 'blocked' and stop the worker.
- Keep workers low (1 or 2) and use OSM for bulk coverage. Google Maps is
  best used to add ratings, review counts and phones to towns you care about.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from typing import Any, Callable

from .. import db, geo
from ..net import Blocked

RESULT_CAP = 110  # Google shows at most about 120 results per search
# Google fills a result list to about 120 even in a small town by pulling in places from
# further away, so a full list alone does not mean there are more places. Zoom in only
# when the search also found this many places we had not seen before.
NEW_FOR_SPLIT = 30
DEFAULT_ZOOM = 13


# "--search all": Google Maps has no "every business" search, so we run
# these everyday business types one by one in every town.
ALL_TERMS = [
    "restaurant", "cafe", "bakery", "sweets shop", "hotel", "guest house", "grocery store", "supermarket",
    "general store", "clothing store", "boutique", "shoe store", "jewelry store", "cosmetics store",
    "mobile phone shop", "electronics store", "computer shop", "hardware store", "furniture store",
    "paint store", "pharmacy", "hospital", "clinic", "doctor", "dentist", "medical laboratory",
    "school", "college", "academy", "beauty salon", "barber shop", "gym", "real estate agency",
    "travel agency", "car dealer", "car repair", "motorcycle shop", "tyre shop", "petrol station", "bank",
    "insurance agency", "lawyer", "accountant", "printing shop", "tailor", "photographer", "wedding hall",
    "construction company", "building materials", "courier service", "veterinary",
]


# Villages get a few broad searches only: 51 searches in every village would take weeks.
VILLAGE_TERMS = ["shop", "store", "restaurant", "clinic", "school"]


def expand_queries(search: str) -> list[str]:
    out: list[str] = []
    for q in (s.strip() for s in search.split(",")):
        if not q:
            continue
        out += ALL_TERMS if q.lower() == "all" else [q]
    return list(dict.fromkeys(out))


def plan(area: geo.Area, queries: list[str], place_kinds: tuple[str, ...], max_places: int | None,
         towns_list: list[dict] | None = None) -> list[dict]:
    small = (area.north - area.south) < 0.3 and (area.east - area.west) < 0.3
    places: list[dict] = list(towns_list or [])
    if not places and not small and "none" not in place_kinds:
        try:
            places = geo.towns(area, place_kinds)
        except (ConnectionError, geo.OverpassError):
            places = []  # town list unavailable: fall back to the area centre
    if not places:
        # Small area with no town nodes: search at its centre.
        places = [{"name": area.name.split(",")[0], "lat": (area.south + area.north) / 2,
                   "lng": (area.west + area.east) / 2, "place": "area"}]
    if max_places:
        places = places[:max_places]
    out = []
    for p in places:
        small_place = p.get("place") in ("village", "hamlet")
        terms = [q for q in VILLAGE_TERMS] if small_place and len(queries) > len(VILLAGE_TERMS) else queries
        zoom = 15 if small_place else DEFAULT_ZOOM
        out += [{"query": q, "near": p["name"], "lat": p["lat"], "lng": p["lng"], "zoom": zoom} for q in terms]
    # Towns first, so the most useful results arrive early.
    return out


# ------------------------------------------------------------------ parsing

_ID_RX = re.compile(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)")
_LAT_RX = re.compile(r"!3d(-?\d+\.\d+)")
_LNG_RX = re.compile(r"!4d(-?\d+\.\d+)")
_PHONE_RX = re.compile(r"(\+?\d[\d \-()]{6,}\d)")


def parse_place_url(href: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if m := _ID_RX.search(href):
        out["gmaps_id"] = m.group(1)
    if m := _LAT_RX.search(href):
        out["lat"] = float(m.group(1))
    if m := _LNG_RX.search(href):
        out["lng"] = float(m.group(1))
    return out


def parse_card_text(text: str) -> dict[str, Any]:
    """Pull rating, reviews, category, address and phone out of a result card's text."""
    out: dict[str, Any] = {}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines:
        low = ln.lower()
        if "permanently closed" in low:
            out["closed"] = "permanent"
        elif "temporarily closed" in low:
            out.setdefault("closed", "temporary")
        m = re.match(r"^(\d\.\d)\s*\(?([\d,]+)?\)?", ln)
        if m and "rating" not in out:
            out["rating"] = float(m.group(1))
            if m.group(2):
                out["reviews"] = int(m.group(2).replace(",", ""))
            continue
        if "·" in ln and "category" not in out:
            parts = [p.strip() for p in ln.split("·") if p.strip()]
            if parts and not re.match(r"^[\d.]+$", parts[0]):
                out["category"] = parts[0]
            if len(parts) > 1 and not _PHONE_RX.fullmatch(parts[-1]):
                out["address"] = parts[-1]
        m = _PHONE_RX.search(ln)
        if m and "phone" not in out and not re.match(r"^\d\.\d", ln):
            digits = re.sub(r"\D", "", m.group(1))
            if 7 <= len(digits) <= 15:
                out["phone"] = m.group(1).strip()
    return out


def search_url(query: str, near: str, lat: float, lng: float, zoom: int) -> str:
    q = urllib.parse.quote(f"{query} near {near}")
    return f"https://www.google.com/maps/search/{q}/@{lat},{lng},{zoom}z?hl=en"


# ------------------------------------------------------------------ browser

class Browser:
    """One Chromium per worker thread."""

    def __init__(self, headed: bool = False):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise SystemExit("Google Maps needs Playwright: pip install playwright && python -m playwright install chromium")
        import os
        self._pw = sync_playwright().start()
        # LEADHUNTER_BROWSER=chrome or msedge uses the browser already installed (no Chromium download).
        channel = os.environ.get("LEADHUNTER_BROWSER") or None
        self.browser = self._pw.chromium.launch(headless=not headed, channel=channel)
        self.ctx = self.browser.new_context(locale="en-US", viewport={"width": 1280, "height": 900})
        self.page = self.ctx.new_page()

    def close(self) -> None:
        try:
            self.browser.close()
        finally:
            self._pw.stop()


def _blocked(page) -> bool:
    url = page.url
    if "/sorry/" in url:
        return True
    try:
        body = page.inner_text("body", timeout=2000)[:3000].lower()
    except Exception:
        return False
    return "unusual traffic" in body or "not a robot" in body


def _handle_consent(page) -> None:
    """EU consent page: choose 'Reject all' (the privacy-preserving option)."""
    if "consent." not in page.url:
        return
    for label in ("Reject all", "Reject All"):
        btn = page.get_by_role("button", name=label)
        if btn.count():
            btn.first.click()
            page.wait_for_load_state("domcontentloaded")
            return


def scrape_search(page, url: str, limit: int = 200, details: bool = False,
                  known: Callable[[dict[str, Any]], bool] | None = None) -> list[dict[str, Any]]:
    """Read one search result list. With details, open each place page, except places
    that `known` says were already read in an earlier search (marked `_known`)."""
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    _handle_consent(page)
    for wait in (60, 180):
        if not _blocked(page):
            break
        time.sleep(wait)
        page.reload(wait_until="domcontentloaded")
    if _blocked(page):
        raise Blocked("Google Maps showed an unusual-traffic page")

    feed = page.locator('div[role="feed"]')
    try:
        feed.wait_for(timeout=15000)
    except Exception:
        # A single exact match opens the place page directly, or nothing was found.
        if "/maps/place/" not in page.url:
            return []
        one = _read_place_page(page)
        return [{**one, "_href": page.url}] if one.get("name") else []

    seen = 0
    stale = 0
    while True:
        cards = page.locator('div[role="feed"] a[href*="/maps/place/"]')
        count = cards.count()
        if count >= limit:
            break
        end = page.locator("text=You've reached the end of the list")
        if end.count():
            break
        feed.evaluate("el => el.scrollBy(0, el.scrollHeight)")
        time.sleep(1.5)
        stale = stale + 1 if count == seen else 0
        seen = count
        if stale >= 4:
            break

    results = []
    cards = page.locator('div[role="feed"] a[href*="/maps/place/"]')
    for i in range(min(cards.count(), limit)):
        a = cards.nth(i)
        href = a.get_attribute("href") or ""
        name = a.get_attribute("aria-label") or ""
        try:
            text = a.locator("xpath=..").inner_text(timeout=3000)
        except Exception:
            text = ""
        rec = {"name": name.strip(), **parse_place_url(href), **parse_card_text(text), "_href": href}
        if rec["name"]:
            rec["_known"] = bool(known and known(rec))
            results.append(rec)

    if details:
        for rec in results:
            if rec["_known"]:
                continue  # already opened in an earlier search, do not visit it again
            try:
                page.goto(rec["_href"], wait_until="domcontentloaded", timeout=45000)
                if _blocked(page):
                    raise Blocked("Google Maps showed an unusual-traffic page")
                rec.update({k: v for k, v in _read_place_page(page).items() if v and k != "name"})
                time.sleep(2.0)
            except Blocked:
                raise
            except Exception:
                continue
    return results


def _read_place_page(page) -> dict[str, Any]:
    out: dict[str, Any] = {**parse_place_url(page.url)}
    try:
        page.locator("h1").first.wait_for(timeout=10000)
        out["name"] = page.locator("h1").first.inner_text().strip()
    except Exception:
        pass
    def attr(sel: str, name: str) -> str | None:
        loc = page.locator(sel)
        return loc.first.get_attribute(name) if loc.count() else None
    if (tel := attr('button[data-item-id^="phone:tel:"]', "data-item-id")):
        out["phone"] = tel.split("phone:tel:", 1)[1]
    if (site := attr('a[data-item-id="authority"]', "href")):
        out["website"] = site
    if (addr := attr('button[data-item-id="address"]', "aria-label")):
        out["address"] = addr.replace("Address:", "").strip()
    cat = page.locator('button[jsaction*="category"]')
    if cat.count():
        try:
            out["category"] = cat.first.inner_text(timeout=2000).strip()
        except Exception:
            pass
    if page.locator("text=Permanently closed").count():
        out["closed"] = "permanent"
    return out


# ------------------------------------------------------------------ task

_browsers: dict[int, Browser] = {}


def _seen_on_maps(con, rec: dict[str, Any]) -> bool:
    """True when this place is already stored from an earlier Google Maps search."""
    row = db.find_existing(con, rec)
    return row is not None and "gmaps" in json.loads(row["sources"] or "[]")


def run_task(con, payload: dict[str, Any], requeue, *, headed: bool = False, details: bool = False) -> int:
    import threading
    tid = threading.get_ident()
    if tid not in _browsers:
        _browsers[tid] = Browser(headed=headed)
    page = _browsers[tid].page
    url = search_url(payload["query"], payload["near"], payload["lat"], payload["lng"], payload.get("zoom", DEFAULT_ZOOM))
    results = scrape_search(page, url, details=details, known=lambda r: _seen_on_maps(con, r))
    new = sum(1 for r in results if not r.get("_known"))
    for rec in results:
        rec.pop("_known", None)
        rec["maps_url"] = rec.pop("_href", None) or None
        if rec.get("closed") == "permanent":
            continue  # never store permanently closed places
        rec["query"] = payload["query"]
        rec.setdefault("city", payload["near"])
        db.upsert_business(con, rec, "gmaps")
    # Deep scan: a full result list with many new places means there are more, so zoom in on 4 quarters.
    zoom = payload.get("zoom", DEFAULT_ZOOM)
    if len(results) >= RESULT_CAP and new >= NEW_FOR_SPLIT and zoom < 17:
        step = 0.04 * (2 ** (DEFAULT_ZOOM - zoom))
        for dlat in (-step, step):
            for dlng in (-step, step):
                requeue({**payload, "lat": payload["lat"] + dlat, "lng": payload["lng"] + dlng, "zoom": zoom + 1})
    time.sleep(3.0)
    return len(results)


def close_current() -> None:
    """Close this thread's browser (Playwright objects must close on their own thread)."""
    import threading
    b = _browsers.pop(threading.get_ident(), None)
    if b:
        try:
            b.close()
        except Exception:
            pass
