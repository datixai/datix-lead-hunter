"""Export leads to CSV, Excel, JSON, HubSpot or Pipedrive import files."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

COLUMNS = [
    "id", "name", "category", "phone", "email", "email_status", "website", "address", "city", "region",
    "country", "lat", "lng", "rating", "reviews", "score", "score_reasons", "instagram", "facebook",
    "linkedin", "tiktok", "youtube", "x", "whatsapp", "other_emails", "tech", "sources", "osm_id", "gmaps_id",
]

HUBSPOT = {"Company name": "name", "Phone Number": "phone", "Email": "email", "Website URL": "website",
           "Street Address": "address", "City": "city", "State/Region": "region", "Country/Region": "country",
           "Industry": "category", "Lead score": "score"}
PIPEDRIVE = {"Organization - Name": "name", "Organization - Address": "address", "Person - Name": "name",
             "Person - Email": "email", "Person - Phone": "phone", "Organization - Website": "website",
             "Note - Content": "score_reasons"}

ATTRIBUTION = "Business data includes OpenStreetMap data (c) OpenStreetMap contributors, ODbL."


def query(con, *, min_score: int | None = None, has_email: bool = False, has_phone: bool = False,
          no_website: bool = False, category: str | None = None, city: str | None = None,
          limit: int | None = None) -> list[dict[str, Any]]:
    where, args = ["1=1"], []
    if min_score is not None:
        where.append("COALESCE(score,0) >= ?"); args.append(min_score)
    if has_email:
        where.append("email IS NOT NULL AND email != '' AND COALESCE(email_status,'') NOT IN ('invalid','no_mx','disposable')")
    if has_phone:
        where.append("phone IS NOT NULL AND phone != ''")
    if no_website:
        where.append("(website IS NULL OR website = '')")
    if category:
        where.append("(category LIKE ? OR query LIKE ?)"); args += [f"%{category}%", f"%{category}%"]
    if city:
        where.append("(city LIKE ? OR address LIKE ?)"); args += [f"%{city}%", f"%{city}%"]
    sql = f"SELECT * FROM businesses WHERE {' AND '.join(where)} ORDER BY COALESCE(score,0) DESC, reviews DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = []
    for r in con.execute(sql, args):
        d = dict(r)
        socials = json.loads(d.get("socials") or "{}")
        emails = json.loads(d.get("emails") or "[]")
        d.update({k: socials.get(k) for k in ("instagram", "facebook", "linkedin", "tiktok", "youtube", "x", "whatsapp")})
        d["other_emails"] = ";".join(e for e in emails if e != d.get("email"))
        d["tech"] = ",".join(k for k, v in json.loads(d.get("tech") or "{}").items() if v is True)
        d["sources"] = ",".join(json.loads(d.get("sources") or "[]"))
        rows.append(d)
    return rows


def _safe(v: Any) -> Any:
    """Stop spreadsheet formula injection from scraped text."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def write(rows: list[dict[str, Any]], out: str, fmt: str) -> Path:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        path.write_text(json.dumps({"attribution": ATTRIBUTION, "leads": [{k: r.get(k) for k in COLUMNS} for r in rows]},
                                   indent=1, ensure_ascii=False), "utf-8")
        return path
    if fmt in ("hubspot", "pipedrive"):
        mapping = HUBSPOT if fmt == "hubspot" else PIPEDRIVE
        header, table = list(mapping), [[_safe(r.get(src)) for src in mapping.values()] for r in rows]
    else:
        header, table = COLUMNS, [[_safe(r.get(c)) for c in COLUMNS] for r in rows]
    if fmt == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            raise SystemExit("Excel export needs openpyxl: pip install openpyxl")
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"
        ws.append(header)
        for row in table:
            ws.append(row)
        ws.freeze_panes = "A2"
        wb.create_sheet("About").append([ATTRIBUTION])
        wb.save(path)
        return path
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(table)
    return path
