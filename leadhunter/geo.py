"""Turn a place name ("Kenya", "Austin, Texas") into an OSM area,
a bounding box, tiles and a list of towns.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from . import net

CACHE = Path("leadhunter-data") / "geo-cache.json"
# Public Overpass instances listed on the OSM wiki. Override with
# LEADHUNTER_OVERPASS="url1,url2" (for example your own Overpass server,
# which is the right choice for repeated country-size jobs).
ENDPOINTS = [u.strip() for u in os.environ.get("LEADHUNTER_OVERPASS", "").split(",") if u.strip()] or [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
_ep_lock = threading.Lock()
_ep_busy = {e: 0 for e in ENDPOINTS}
_ep_bad: dict[str, float] = {}
_ep_sem = {e: threading.Semaphore(2) for e in ENDPOINTS}


@dataclass
class Area:
    name: str
    osm_type: str
    osm_id: int
    south: float
    west: float
    north: float
    east: float
    country_code: str | None = None

    @property
    def overpass_area_id(self) -> int | None:
        if self.osm_type == "relation":
            return 3_600_000_000 + self.osm_id
        if self.osm_type == "way":
            return 2_400_000_000 + self.osm_id
        return None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _cache() -> dict:
    try:
        return json.loads(CACHE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def resolve_area(query: str) -> Area:
    cache = _cache()
    key = query.strip().lower()
    if key in cache:
        return Area(**cache[key])
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "limit": 5, "addressdetails": 1}
    )
    results = net.get_json(url)
    results = [r for r in results if r.get("osm_type") in ("relation", "way")] or results
    if not results:
        raise SystemExit(f"Could not find the area '{query}' on OpenStreetMap.")
    r = results[0]
    s, n, w, e = (float(x) for x in r["boundingbox"])
    area = Area(
        name=r.get("display_name", query), osm_type=r["osm_type"], osm_id=int(r["osm_id"]),
        south=s, west=w, north=n, east=e,
        country_code=(r.get("address") or {}).get("country_code"),
    )
    cache[key] = area.to_dict()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1), "utf-8")
    return area


def tiles(area: Area, size_deg: float) -> list[tuple[float, float, float, float]]:
    """Split the bounding box into (s, w, n, e) tiles of about size_deg."""
    rows = max(1, math.ceil((area.north - area.south) / size_deg))
    cols = max(1, math.ceil((area.east - area.west) / size_deg))
    dlat = (area.north - area.south) / rows
    dlng = (area.east - area.west) / cols
    out = []
    for i in range(rows):
        for j in range(cols):
            s = area.south + i * dlat
            w = area.west + j * dlng
            out.append((round(s, 5), round(w, 5), round(s + dlat, 5), round(w + dlng, 5)))
    return out


def split_tile(t: tuple[float, float, float, float]) -> list[tuple[float, float, float, float]]:
    s, w, n, e = t
    ms, me = (s + n) / 2, (w + e) / 2
    return [(s, w, ms, me), (s, me, ms, e), (ms, w, n, me), (ms, me, n, e)]


def area_filter(area: Area) -> tuple[str, str]:
    """Overpass prelude and filter that keep results inside the real border."""
    aid = area.overpass_area_id
    if aid is None:
        return "", ""
    return f"area({aid})->.a;", "(area.a)"


def towns(area: Area, kinds: tuple[str, ...] = ("city", "town")) -> list[dict]:
    """All populated places of the given kinds inside the area, biggest first."""
    prelude, filt = area_filter(area)
    bbox = f"({area.south},{area.west},{area.north},{area.east})"
    rx = "|".join(kinds)
    q = f'[out:json][timeout:300];{prelude}node["place"~"^({rx})$"]["name"]{filt}{bbox};out tags center;'
    data = overpass(q)
    rank = {k: i for i, k in enumerate(("city", "town", "village", "suburb", "hamlet"))}
    out = []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        try:
            pop = int(str(t.get("population", "0")).replace(",", "").split()[0])
        except ValueError:
            pop = 0
        out.append({
            "name": t.get("name:en") or t.get("name"), "place": t.get("place"),
            "lat": el["lat"], "lng": el["lon"], "population": pop,
        })
    out.sort(key=lambda p: (rank.get(p["place"], 9), -p["population"]))
    return out


def _pick_endpoint() -> tuple[str, threading.Semaphore]:
    """Least-busy public Overpass instance. Each allows ~2 queries at once per user."""
    with _ep_lock:
        live = [e for e in ENDPOINTS if _ep_bad.get(e, 0) < time.time()] or ENDPOINTS
        ep = min(live, key=lambda e: _ep_busy[e])
        _ep_busy[ep] += 1
    return ep, _ep_sem[ep]


def overpass(query: str) -> dict:
    data = urllib.parse.urlencode({"data": query}).encode()
    last_err: Exception | None = None
    for _ in range(len(ENDPOINTS) * 2):
        ep, sem = _pick_endpoint()
        try:
            with sem:
                status, _, text = net.fetch(ep, method="POST", data=data, timeout=330, retries=1,
                                            headers={"Content-Type": "application/x-www-form-urlencoded"})
        except (ConnectionError, net.Blocked) as e:
            last_err = e
            _ep_bad[ep] = time.time() + 120  # rest this instance for 2 minutes
            continue
        finally:
            with _ep_lock:
                _ep_busy[ep] -= 1
        if status == 504 or (status >= 500 and "timeout" in text.lower()):
            raise OverpassError(f"Overpass timeout at {ep}")
        if status >= 400:
            last_err = ConnectionError(f"Overpass HTTP {status} at {ep}: {text[:150]}")
            _ep_bad[ep] = time.time() + 60
            continue
        break
    else:
        raise ConnectionError(f"All Overpass instances failed: {last_err}")
    out = json.loads(text)
    remark = out.get("remark", "")
    if "runtime error" in remark or "timed out" in remark or "out of memory" in remark:
        raise OverpassError(remark[:200])
    return out


class OverpassError(Exception):
    pass
