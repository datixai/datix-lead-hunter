"""OpenStreetMap source: every named business in an area through the
public Overpass API. Open data (ODbL), so results can be stored and shared
with attribution: "© OpenStreetMap contributors".

Large areas are cut into tiles. A tile that times out is split into four
and put back in the queue, so a whole country finishes piece by piece.
"""

from __future__ import annotations

from typing import Any

from .. import categories, db, geo


def plan(area: geo.Area, cats: list[str], tile_deg: float) -> list[dict[str, Any]]:
    selectors = categories.expand(cats)
    return [{"area": area.to_dict(), "tile": t, "selectors": selectors, "categories": cats}
            for t in geo.tiles(area, tile_deg)]


def build_query(area: geo.Area, tile: tuple, selectors: list[str]) -> str:
    prelude, filt = geo.area_filter(area)
    s, w, n, e = tile
    bbox = f"({s},{w},{n},{e})"
    body = "".join(f'nwr{sel}["name"]{filt}{bbox};' for sel in selectors)
    return f"[out:json][timeout:300];{prelude}({body});out tags center;"


def parse(el: dict[str, Any], query: str) -> dict[str, Any] | None:
    t = el.get("tags", {})
    name = t.get("name:en") or t.get("name")
    if not name:
        return None
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lng = el.get("lon") or (el.get("center") or {}).get("lon")
    addr = ", ".join(x for x in (
        " ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x),
        t.get("addr:suburb"), t.get("addr:city"), t.get("addr:postcode"),
    ) if x) or t.get("addr:full")
    website = t.get("website") or t.get("contact:website") or t.get("url")
    if website and not website.startswith("http"):
        website = "http://" + website
    socials = {k: t[f"contact:{k}"] for k in ("facebook", "instagram", "linkedin", "twitter", "youtube", "tiktok")
               if t.get(f"contact:{k}")}
    rec = {
        "name": name,
        "category": categories.label(t),
        "address": addr or None,
        "city": t.get("addr:city"),
        "region": t.get("addr:province") or t.get("addr:state"),
        "country": t.get("addr:country"),
        "lat": lat, "lng": lng,
        "phone": t.get("phone") or t.get("contact:phone") or t.get("contact:mobile"),
        "website": website,
        "opening_hours": t.get("opening_hours"),
        "osm_id": f"{el['type']}/{el['id']}",
        "query": query,
        "_email": t.get("email") or t.get("contact:email"),
        "_socials": socials,
    }
    return rec


def run_task(con, payload: dict[str, Any], requeue) -> int:
    area = geo.Area(**payload["area"])
    tile = tuple(payload["tile"])
    q = build_query(area, tile, payload["selectors"])
    try:
        data = geo.overpass(q)
    except geo.OverpassError:
        if (tile[2] - tile[0]) > 0.05:
            for sub in geo.split_tile(tile):
                requeue({**payload, "tile": sub})
            return 0
        raise
    n = 0
    label = ",".join(payload.get("categories", []))
    for el in data.get("elements", []):
        rec = parse(el, label)
        if not rec:
            continue
        email, socials = rec.pop("_email"), rec.pop("_socials")
        biz_id, _ = db.upsert_business(con, rec, "osm")
        extra: dict[str, Any] = {}
        if email:
            row = con.execute("SELECT email, emails FROM businesses WHERE id=?", (biz_id,)).fetchone()
            if not row["email"]:
                extra.update(email=email.split(";")[0].strip(), emails=[email.split(";")[0].strip()])
        if socials:
            extra["socials"] = socials
        if extra:
            db.update_business(con, biz_id, **extra)
        n += 1
    return n
