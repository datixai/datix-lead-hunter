"""Offline OpenStreetMap import: the fastest way to get every business in a
whole country or state.

1. Download the country extract once from Geofabrik (free, updated daily).
2. Read it locally with pyosmium, keep named businesses that match the
   categories and fall inside the area's real border (point in polygon).

No rate limits and no shared servers. A mid-size country takes a few minutes.
Needs: pip install osmium
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .. import USER_AGENT, categories, db, net
from . import osm

INDEX = "https://download.geofabrik.de/index-v1-nogeom.json"


# ---------------------------------------------------------------- download

def find_extract(name: str) -> tuple[str, str]:
    """Return (id, pbf_url) for a Geofabrik region such as 'pakistan' or 'germany'."""
    data = net.get_json(INDEX, timeout=60)
    want = name.strip().lower().replace(" ", "-")
    best = None
    for f in data["features"]:
        p = f["properties"]
        names = {p["id"].lower(), p.get("name", "").lower().replace(" ", "-")}
        if want in names:
            best = p
            break
    if best is None:
        raise SystemExit(f"No Geofabrik extract called '{name}'. See https://download.geofabrik.de/")
    return best["id"], best["urls"]["pbf"]


def download(name: str, folder: Path, progress: Callable[[str], None] | None = None) -> Path:
    region, url = find_extract(name)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / Path(urllib.parse.urlsplit(url).path).name
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return path  # a week old is fresh enough for lead lists
    tmp = path.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last = 0.0
        while chunk := resp.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if progress and time.time() - last > 10:
                last = time.time()
                progress(f"{region}: {done >> 20} of {total >> 20} MB")
    tmp.replace(path)
    return path


# ---------------------------------------------------------------- polygon

def area_polygon(query: str) -> list[list[list[tuple[float, float]]]]:
    """Area border from Nominatim as a list of polygons (each a list of rings of (lng, lat))."""
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "limit": 3, "polygon_geojson": 1, "polygon_threshold": 0.0005})
    results = [r for r in net.get_json(url, timeout=60)
               if r.get("geojson", {}).get("type") in ("Polygon", "MultiPolygon")]
    if not results:
        raise SystemExit(f"No border polygon found for '{query}'. Use a state or country name.")
    g = results[0]["geojson"]
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    return [[[(pt[0], pt[1]) for pt in ring] for ring in poly] for poly in polys]


def _in_ring(x: float, y: float, ring) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi:
            inside = not inside
        j = i
    return inside


class Border:
    def __init__(self, polys):
        self.polys = polys
        xs = [p[0] for poly in polys for p in poly[0]]
        ys = [p[1] for poly in polys for p in poly[0]]
        self.box = (min(xs), min(ys), max(xs), max(ys))

    def contains(self, lng: float, lat: float) -> bool:
        x0, y0, x1, y1 = self.box
        if not (x0 <= lng <= x1 and y0 <= lat <= y1):
            return False
        for poly in self.polys:
            if _in_ring(lng, lat, poly[0]) and not any(_in_ring(lng, lat, hole) for hole in poly[1:]):
                return True
        return False


# ---------------------------------------------------------------- import

def import_file(con, path: Path, cats: list[str], border: Border | None, label: str,
                progress: Callable[[str], None] | None = None) -> dict[str, int]:
    try:
        import osmium
    except ImportError:
        raise SystemExit("Offline import needs pyosmium: pip install osmium")
    match = categories.matcher(cats)
    stats = {"matched": 0, "outside_area": 0, "created": 0, "merged": 0}
    batch: list[dict[str, Any]] = []

    def flush():
        for el in batch:
            rec = osm.parse(el, label)
            if not rec:
                continue
            email, socials = rec.pop("_email"), rec.pop("_socials")
            biz_id, created = db.upsert_business(con, rec, "osm")
            stats["created" if created else "merged"] += 1
            extra: dict[str, Any] = {}
            if email:
                e = email.split(";")[0].strip()
                extra.update(email=e, emails=[e])
            if socials:
                extra["socials"] = socials
            if extra:
                db.update_business(con, biz_id, **extra)
        batch.clear()
        if progress:
            progress(f"{stats['created']} new, {stats['merged']} merged")

    def keep(kind: str, oid: int, tags: dict, lat: float, lng: float):
        if border and not border.contains(lng, lat):
            stats["outside_area"] += 1
            return
        stats["matched"] += 1
        el = {"type": kind, "id": oid, "tags": tags}
        if kind == "node":
            el.update(lat=lat, lon=lng)
        else:
            el["center"] = {"lat": lat, "lon": lng}
        batch.append(el)
        if len(batch) >= 2000:
            flush()

    class Handler(osmium.SimpleHandler):
        def node(self, n):
            if n.tags and match(n.tags) and n.location.valid():
                keep("node", n.id, dict(n.tags), n.location.lat, n.location.lon)

        def way(self, w):
            if not (w.tags and match(w.tags)):
                return
            lats, lngs = [], []
            for nd in w.nodes:
                if nd.location.valid():
                    lats.append(nd.location.lat)
                    lngs.append(nd.location.lon)
            if lats:
                keep("way", w.id, dict(w.tags), sum(lats) / len(lats), sum(lngs) / len(lngs))

    Handler().apply_file(str(path), locations=True, idx="flex_mem")
    flush()
    return stats


def towns(path: Path, border: Border | None, kinds: tuple[str, ...] = ("city", "town")) -> list[dict]:
    """Every populated place of these kinds inside the border, biggest first (from a local file)."""
    try:
        import osmium
    except ImportError:
        raise SystemExit("Reading towns from a .pbf needs pyosmium: pip install osmium")
    found: list[dict] = []

    class H(osmium.SimpleHandler):
        def node(self, n):
            kind = n.tags.get("place")
            if kind not in kinds or "name" not in n.tags or not n.location.valid():
                return
            lat, lng = n.location.lat, n.location.lon
            if border and not border.contains(lng, lat):
                return
            try:
                pop = int(str(n.tags.get("population", "0")).replace(",", "").split()[0])
            except ValueError:
                pop = 0
            found.append({"name": n.tags.get("name:en") or n.tags.get("name"), "place": kind,
                          "lat": lat, "lng": lng, "population": pop})

    H().apply_file(str(path))
    rank = {k: i for i, k in enumerate(("city", "town", "village", "suburb", "hamlet"))}
    found.sort(key=lambda p: (rank.get(p["place"], 9), -p["population"]))
    return found


def run(con, area_query: str | None, extract: str | None, file: str | None, cats: list[str],
        data_dir: Path, progress=None) -> dict[str, Any]:
    if file:
        path = Path(file)
    elif extract:
        path = download(extract, data_dir / "extracts", progress)
    else:
        raise SystemExit("Pass --extract <geofabrik region, e.g. pakistan> or --file <path.osm.pbf>")
    border = Border(area_polygon(area_query)) if area_query else None
    started = time.time()
    stats = import_file(con, path, cats, border, ",".join(cats), progress)
    stats["file"] = str(path)
    stats["seconds"] = round(time.time() - started)
    return stats
