"""Command line: `leadhunter <command>` (or `python -m leadhunter <command>`).

Every command prints a short JSON summary (counts and file paths), never
the scraped pages themselves, so an AI agent driving it does not read
untrusted web text by accident.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, categories, db, enrich, export, geo, score, worker
from .sources import gmaps, osm


def out(obj) -> None:
    print(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


def _con(a):
    return db.connect(a.db)


# ---------------------------------------------------------------- commands

def cmd_doctor(a):
    checks = {"python": sys.version.split()[0], "db": str(Path(a.db).resolve())}
    try:
        import playwright  # noqa: F401
        checks["playwright"] = "installed (Google Maps available)"
    except ImportError:
        checks["playwright"] = "missing (only needed for Google Maps): pip install playwright && python -m playwright install chromium"
    try:
        import openpyxl  # noqa: F401
        checks["openpyxl"] = "installed (Excel export available)"
    except ImportError:
        checks["openpyxl"] = "missing (only needed for .xlsx): pip install openpyxl"
    try:
        import osmium  # noqa: F401
        checks["osmium"] = "installed (offline country import available)"
    except ImportError:
        checks["osmium"] = "missing (only needed for import-osm): pip install osmium"
    import os
    checks["reddit_api"] = "set" if os.environ.get("REDDIT_CLIENT_ID") else "not set (needed for reddit)"
    checks["youtube_api"] = "set" if os.environ.get("YOUTUBE_API_KEY") else "not set (needed for youtube)"
    _con(a)
    out(checks)


def cmd_categories(a):
    out({"categories": sorted(categories.CATEGORIES), "groups": categories.GROUPS,
         "also": ["all", "any raw OSM tag such as shop=bakery"]})


def cmd_area(a):
    area = geo.resolve_area(a.area)
    d = area.to_dict()
    d["osm_tiles_at_1_deg"] = len(geo.tiles(area, 1.0))
    out(d)


def _plan_osm(con, a) -> int:
    area = geo.resolve_area(a.area)
    cats = [c.strip() for c in a.category.split(",")]
    payloads = osm.plan(area, cats, a.tile_deg)
    job = db.create_job(con, "osm", f"OSM {a.category} in {a.area}", {"area": a.area, "categories": cats})
    db.add_tasks(con, job, "osm", payloads)
    return job


def _plan_gmaps(con, a) -> int:
    if not a.accept_google_tos:
        raise SystemExit("Google Maps scraping is against Google's Terms of Service. Re-run with "
                         "--accept-google-tos if you accept that risk, or use 'plan osm' instead.")
    area = geo.resolve_area(a.area)
    queries = [q.strip() for q in a.query.split(",") if q.strip()]
    kinds = tuple(k.strip() for k in a.places.split(","))
    payloads = gmaps.plan(area, queries, kinds, a.max_places)
    job = db.create_job(con, "gmaps", f"Google Maps {a.query} in {a.area}",
                        {"area": a.area, "queries": queries, "places": kinds})
    db.add_tasks(con, job, "gmaps", payloads)
    return job


def cmd_plan(a):
    con = _con(a)
    if a.source == "osm":
        job = _plan_osm(con, a)
    elif a.source == "gmaps":
        job = _plan_gmaps(con, a)
    else:
        payloads = enrich.plan(con, only_missing=not a.all, min_score=a.min_score)
        job = db.create_job(con, "enrich", "Website enrichment", {"count": len(payloads)})
        db.add_tasks(con, job, "enrich", payloads)
    out(db.job_status(con, job))


def cmd_work(a):
    opts = {"headed": a.headed, "details": a.details}
    out(worker.run_job(a.db, a.job, a.workers, opts, quiet=a.quiet))


def cmd_status(a):
    con = _con(a)
    if a.job:
        out(db.job_status(con, a.job))
        return
    jobs = [db.job_status(con, r["id"]) for r in con.execute("SELECT id FROM jobs ORDER BY id DESC LIMIT 20")]
    totals = con.execute("""SELECT COUNT(*) businesses,
        SUM(email IS NOT NULL AND email!='') with_email, SUM(phone IS NOT NULL AND phone!='') with_phone,
        SUM(website IS NOT NULL AND website!='') with_website, SUM(enriched_at IS NOT NULL) enriched
        FROM businesses""").fetchone()
    signals = {r["source"]: r["n"] for r in con.execute("SELECT source, COUNT(*) n FROM signals GROUP BY source")}
    out({"totals": dict(totals), "signals": signals, "jobs": jobs})


def cmd_retry(a):
    con = _con(a)
    out({"requeued": db.retry_failed(con, a.job) + db.reset_stale(con, a.job, 0)})


def cmd_verify(a):
    out({"email_status": enrich.verify_all(_con(a), only_missing=not a.all)})


def cmd_score(a):
    out({"scored": score.score_all(_con(a), a.offer), "offer": a.offer})


def _filters(a):
    return dict(min_score=a.min_score, has_email=a.has_email, has_phone=a.has_phone,
                no_website=a.no_website, category=a.category, city=a.city, limit=a.limit)


def cmd_export(a):
    rows = export.query(_con(a), **_filters(a))
    fmt = a.format or (Path(a.out).suffix.lstrip(".") or "csv")
    path = export.write(rows, a.out, fmt)
    out({"exported": len(rows), "file": str(path.resolve()), "format": fmt})


def cmd_sheet(a):
    from . import sheet
    out(sheet.write(_con(a), a.out, cc=a.phone_cc, source=a.source, category=a.category,
                    city=a.city, query=a.query, min_score=a.min_score,
                    with_message=a.with_message, sender=a.sender, llm=a.llm))


def cmd_messages(a):
    from . import sheet
    log = None if a.quiet else (lambda m: print(m, file=sys.stderr, flush=True))
    out(sheet.refresh_messages(a.file, a.sender, a.llm, a.overwrite, log))


def cmd_maps_sheet(a):
    """Google Maps search -> details -> website emails -> clean 12-column sheet (added to the same file)."""
    from . import sheet
    if not a.accept_google_tos:
        raise SystemExit("Google Maps scraping is against Google's Terms of Service. Re-run with "
                         "--accept-google-tos if you accept that risk.")
    con = _con(a)
    title = f"Google Maps {a.search} in {a.area}"
    queries = gmaps.expand_queries(a.search)
    old = con.execute("SELECT id FROM jobs WHERE kind='gmaps' AND title=? AND status!='done' ORDER BY id DESC",
                      (title,)).fetchone()
    if old:
        job = old["id"]  # same search again: carry on where it stopped, do not repeat finished searches
    else:
        area = geo.resolve_area(a.area)
        kinds = tuple(k.strip() for k in a.places.split(","))
        town_list = None
        if a.towns_pbf:
            from .sources import pbf
            town_list = pbf.towns(Path(a.towns_pbf), pbf.Border(pbf.area_polygon(a.area)), kinds)
            if a.max_places:
                town_list = town_list[:a.max_places]
        payloads = gmaps.plan(area, queries, kinds, a.max_places, town_list)
        job = db.create_job(con, "gmaps", title, {"area": a.area, "queries": queries,
                                                  "towns": sorted({p["near"] for p in payloads})})
        db.add_tasks(con, job, "gmaps", payloads)
    if a.plan_only:
        st = db.job_status(con, job)
        st["towns"] = json.loads(con.execute("SELECT params FROM jobs WHERE id=?", (job,)).fetchone()[0]).get("towns")
        st["search_terms"] = len(queries)
        out(st)
        return
    report = {"maps": worker.run_job(a.db, job, a.workers, {"headed": a.headed, "details": True}, quiet=a.quiet)}
    if not a.no_enrich:
        p = enrich.plan(con)
        ejob = db.create_job(con, "enrich", "Website enrichment", {"count": len(p)})
        db.add_tasks(con, ejob, "enrich", p)
        report["websites"] = worker.run_job(a.db, ejob, 8, quiet=a.quiet)
        report["email_status"] = enrich.verify_all(con)
    report["sheet"] = sheet.write(con, a.out, cc=a.phone_cc, source="gmaps",
                                  query=queries[0] if len(queries) == 1 else None,
                                  with_message=a.with_message, sender=a.sender, llm=a.llm)
    out(report)


def cmd_top(a):
    rows = export.query(_con(a), **_filters(a))
    out([{k: r.get(k) for k in ("id", "name", "category", "city", "score", "email", "phone", "website", "score_reasons")}
         for r in rows])


def cmd_hunt(a):
    """Plan, scrape, enrich, verify, score and export in one go."""
    con = _con(a)
    report: dict = {"steps": []}
    for src in [s.strip() for s in a.sources.split(",")]:
        if src == "pbf":
            report["steps"].append({"offline_osm": _pbf(con, a)})
            continue
        if src == "osm":
            job = _plan_osm(con, a)
        elif src == "gmaps":
            a.query = a.query or a.category.replace("_", " ")
            job = _plan_gmaps(con, a)
        else:
            raise SystemExit(f"Unknown source {src}")
        w = a.gmaps_workers if src == "gmaps" else a.workers
        report["steps"].append(worker.run_job(a.db, job, w, {"headed": a.headed, "details": a.details}, quiet=a.quiet))
    if not a.no_enrich:
        payloads = enrich.plan(con)
        job = db.create_job(con, "enrich", "Website enrichment", {"count": len(payloads)})
        db.add_tasks(con, job, "enrich", payloads)
        report["steps"].append(worker.run_job(a.db, job, a.workers * 2, quiet=a.quiet))
        report["email_status"] = enrich.verify_all(con)
    report["scored"] = score.score_all(con, a.offer)
    if a.out:
        rows = export.query(con, category=None, min_score=a.min_score)
        fmt = Path(a.out).suffix.lstrip(".") or "csv"
        report["file"] = str(export.write(rows, a.out, fmt).resolve())
        report["exported"] = len(rows)
    out(report)


def _pbf(con, a) -> dict:
    from .sources import pbf
    cats = [c.strip() for c in a.category.split(",")]
    log = None if a.quiet else (lambda m: print(m, file=sys.stderr, flush=True))
    return pbf.run(con, a.area, a.extract, a.file, cats, Path(a.db).parent, log)


def cmd_import_osm(a):
    out(_pbf(_con(a), a))


def cmd_reddit(a):
    from .sources import reddit
    seen, new = reddit.search(_con(a), a.query, a.subreddit, a.time, a.limit)
    out({"posts_seen": seen, "new_signals": new})


def cmd_youtube(a):
    from .sources import youtube
    seen, new = youtube.search(_con(a), a.query, a.region, a.pages)
    out({"channels_seen": seen, "new_signals": new})


def cmd_signals(a):
    con = _con(a)
    sql = "SELECT id, source, title, url, author, community, intent_score, intent_reasons, emails, metrics FROM signals"
    where, args = [], []
    if a.source:
        where.append("source=?"); args.append(a.source)
    if a.min_intent is not None:
        where.append("COALESCE(intent_score,0)>=?"); args.append(a.min_intent)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY COALESCE(intent_score,0) DESC, id DESC LIMIT ?"
    args.append(a.limit)
    rows = [dict(r) for r in con.execute(sql, args)]
    if a.out:
        export_rows = [{**r, "emails": ";".join(json.loads(r["emails"] or "[]"))} for r in rows]
        import csv
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(export_rows[0]) if export_rows else ["id"])
            w.writeheader()
            for r in export_rows:
                w.writerow({k: export._safe(v) for k, v in r.items()})
        out({"exported": len(rows), "file": str(p.resolve())})
    else:
        out([{k: r[k] for k in ("id", "source", "title", "url", "community", "intent_score", "intent_reasons")} for r in rows])


# ---------------------------------------------------------------- parser

def _add_filters(p):
    p.add_argument("--min-score", type=int)
    p.add_argument("--has-email", action="store_true")
    p.add_argument("--has-phone", action="store_true")
    p.add_argument("--no-website", action="store_true")
    p.add_argument("--category")
    p.add_argument("--city")
    p.add_argument("--limit", type=int)


def _add_area(p, need_cat=True):
    p.add_argument("--area", required=True, help='Country, region or city, e.g. "Kenya" or "Austin, Texas"')
    p.add_argument("--category", required=need_cat, default="all", help="dentist, health, all, or shop=bakery (comma list)")
    p.add_argument("--tile-deg", type=float, default=1.0, help="OSM tile size in degrees (auto-splits on timeout)")
    p.add_argument("--query", help="Google Maps search words, comma list (default: the category)")
    p.add_argument("--places", default="city,town", help="Town kinds to search on Google Maps: city,town,village")
    p.add_argument("--max-places", type=int, help="Only the N biggest towns (Google Maps)")
    p.add_argument("--accept-google-tos", action="store_true", help="Required for Google Maps")
    p.add_argument("--headed", action="store_true", help="Show the browser (Google Maps)")
    p.add_argument("--details", action="store_true", help="Open each place for phone and website (slower)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="leadhunter", description="Datix Lead Hunter " + __version__)
    ap.add_argument("--db", default=db.DEFAULT_DB, help="SQLite file (default leadhunter-data/leads.db or $LEADHUNTER_DB)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="Check setup").set_defaults(fn=cmd_doctor)
    sub.add_parser("categories", help="List business categories").set_defaults(fn=cmd_categories)
    p = sub.add_parser("area", help="Look up an area"); p.add_argument("area"); p.set_defaults(fn=cmd_area)

    p = sub.add_parser("plan", help="Create a job of tasks")
    p.add_argument("source", choices=["osm", "gmaps", "enrich"])
    p.add_argument("--area")
    p.add_argument("--category", default="all")
    p.add_argument("--tile-deg", type=float, default=1.0)
    p.add_argument("--query", default="")
    p.add_argument("--places", default="city,town")
    p.add_argument("--max-places", type=int)
    p.add_argument("--accept-google-tos", action="store_true")
    p.add_argument("--all", action="store_true", help="enrich: redo already enriched sites")
    p.add_argument("--min-score", type=int, help="enrich: only leads at or above this score")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("work", help="Run a job (safe to run in several terminals at once)")
    p.add_argument("--job", type=int, required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--headed", action="store_true")
    p.add_argument("--details", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_work)

    p = sub.add_parser("status", help="Totals and job progress"); p.add_argument("--job", type=int); p.set_defaults(fn=cmd_status)
    p = sub.add_parser("retry", help="Requeue failed or blocked tasks"); p.add_argument("--job", type=int, required=True); p.set_defaults(fn=cmd_retry)
    p = sub.add_parser("verify", help="Check emails (syntax, MX)"); p.add_argument("--all", action="store_true"); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("score", help="Score leads for an offer")
    p.add_argument("--offer", default="general", choices=list(score.OFFERS)); p.set_defaults(fn=cmd_score)

    p = sub.add_parser("export", help="Write leads to a file")
    p.add_argument("--out", required=True)
    p.add_argument("--format", choices=["csv", "xlsx", "json", "hubspot", "pipedrive"])
    _add_filters(p); p.set_defaults(fn=cmd_export)

    p = sub.add_parser("sheet", help="Clean 12-column sheet (CSV or single-sheet XLSX); adds new rows to an existing file")
    p.add_argument("--out", required=True)
    p.add_argument("--phone-cc", help="Country calling code for local numbers, e.g. 92 (Pakistan), 44 (UK)")
    p.add_argument("--source", choices=["gmaps", "osm"], help="Only businesses from this source")
    p.add_argument("--query", help="Only businesses found by this search word")
    p.add_argument("--category"); p.add_argument("--city"); p.add_argument("--min-score", type=int)
    p.add_argument("--with-message", action="store_true", help="Add 'Has website' and 'Own message' columns after Maps link")
    p.add_argument("--sender", default="our team", help='Who the message is from, e.g. "Datix AI, a software company in AJK"')
    p.add_argument("--llm", help="Rewrite messages with a local model, e.g. ollama:llama3.1 (default: templates, no AI)")
    p.set_defaults(fn=cmd_sheet)

    p = sub.add_parser("maps-sheet", help="Google Maps search to a clean 12-column sheet in one go")
    p.add_argument("--search", required=True,
                   help='What to search, e.g. "restaurants" (comma list), or "all" for about 50 everyday business types')
    p.add_argument("--towns-pbf", help="Take the town list from a local .osm.pbf (when the live servers are down)")
    p.add_argument("--plan-only", action="store_true", help="Only create the job and show the number of searches")
    p.add_argument("--area", required=True, help='City or region, e.g. "Kotli, Pakistan"')
    p.add_argument("--out", required=True, help="CSV or XLSX; an existing file gets only the new rows")
    p.add_argument("--phone-cc", help="Country calling code, e.g. 92")
    p.add_argument("--places", default="city,town", help="For regions: town kinds to search in")
    p.add_argument("--max-places", type=int)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--no-enrich", action="store_true", help="Skip visiting websites for emails")
    p.add_argument("--accept-google-tos", action="store_true")
    p.add_argument("--headed", action="store_true")
    p.add_argument("--with-message", action="store_true", help="Add 'Has website' and 'Own message' columns after Maps link")
    p.add_argument("--sender", default="our team", help='Who the message is from, e.g. "Datix AI, a software company in AJK"')
    p.add_argument("--llm", help="Rewrite messages with a local model, e.g. ollama:llama3.1 (default: templates, no AI)")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_maps_sheet)

    p = sub.add_parser("messages", help="Add or rewrite the Has website and Own message columns of a sheet file")
    p.add_argument("--file", required=True)
    p.add_argument("--sender", default="our team")
    p.add_argument("--llm", help="ollama:<model> to rewrite with a local model")
    p.add_argument("--overwrite", action="store_true", help="Rewrite messages that are already filled")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_messages)

    p = sub.add_parser("top", help="Show the best leads (compact)")
    _add_filters(p); p.set_defaults(fn=cmd_top, limit=20)

    p = sub.add_parser("hunt", help="Everything in one go")
    _add_area(p, need_cat=False)
    p.add_argument("--sources", default="osm", help="pbf (offline, best for states and countries), osm (live), gmaps")
    p.add_argument("--extract", help="pbf: Geofabrik region to download, e.g. pakistan")
    p.add_argument("--file", help="pbf: a local .osm.pbf file")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--gmaps-workers", type=int, default=1)
    p.add_argument("--offer", default="general", choices=list(score.OFFERS))
    p.add_argument("--no-enrich", action="store_true")
    p.add_argument("--min-score", type=int)
    p.add_argument("--out")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_hunt)

    p = sub.add_parser("import-osm", help="Offline: every business in a state or country from a Geofabrik file")
    p.add_argument("--extract", help="Geofabrik region to download, e.g. pakistan, india, germany")
    p.add_argument("--file", help="Use a local .osm.pbf instead")
    p.add_argument("--area", help='Keep only places inside this border, e.g. "Bavaria, Germany"')
    p.add_argument("--category", default="all")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_import_osm)

    p = sub.add_parser("reddit", help="Find buying-intent posts (official API)")
    p.add_argument("--query", required=True); p.add_argument("--subreddit")
    p.add_argument("--time", default="month", choices=["hour", "day", "week", "month", "year", "all"])
    p.add_argument("--limit", type=int, default=250); p.set_defaults(fn=cmd_reddit)

    p = sub.add_parser("youtube", help="Find channels (official API)")
    p.add_argument("--query", required=True); p.add_argument("--region"); p.add_argument("--pages", type=int, default=2)
    p.set_defaults(fn=cmd_youtube)

    p = sub.add_parser("signals", help="Show or export Reddit and YouTube signals")
    p.add_argument("--source", choices=["reddit", "youtube"]); p.add_argument("--min-intent", type=int)
    p.add_argument("--limit", type=int, default=30); p.add_argument("--out"); p.set_defaults(fn=cmd_signals)
    return ap


def main(argv=None) -> None:
    a = build_parser().parse_args(argv)
    geo.CACHE = Path(a.db).parent / "geo-cache.json"
    if getattr(a, "fn", None) is cmd_plan and a.source in ("osm", "gmaps") and not a.area:
        raise SystemExit("--area is required")
    a.fn(a)


if __name__ == "__main__":
    main()
