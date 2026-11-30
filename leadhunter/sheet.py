"""The "sheet" export: one clean table that outreach tools (for example
Piyam) and spreadsheets can read without any clean-up.

- Exactly these 12 headers, in this order, and nothing above them.
- One row per business, no blank rows, merged cells or totals.
- Phones in international form (+92 300 1234567) so the leading zero is
  kept; a mobile number is preferred as the main phone (WhatsApp).
- Empty cells for missing data (never "N/A"), one line per value, plain
  text only (no emoji, no formulas).
- Exporting to an existing file adds only new businesses to that same
  file (same headers), so one file grows over time.
"""

from __future__ import annotations

import csv
import json
import re
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any

from . import db
from .extract import SOCIAL_HOSTS

HEADERS = ["Business name", "Category", "City", "Address", "Phone", "Other phones", "Email",
           "Website", "Owner", "Rating", "Reviews", "Maps link"]
EXTRA = ["Has website", "Own message"]  # optional, after the 12 fixed columns ("Own message" is what Piyam looks for)

# First digit(s) of the national number that mean "mobile", per calling code.
MOBILE_PREFIXES = {
    "92": ("3",), "91": ("6", "7", "8", "9"), "44": ("7",), "971": ("5",), "966": ("5",),
    "880": ("1",), "234": ("7", "8", "9"), "254": ("7", "1"), "27": ("6", "7", "8"),
    "49": ("15", "16", "17"), "33": ("6", "7"), "90": ("5",), "20": ("1",), "62": ("8",),
}
EMPTY_WORDS = {"n/a", "na", "none", "null", "nil", "-", "--", "not found", "not available", "unknown"}
BAD_EMAIL_STATUS = {"invalid", "no_mx", "disposable"}


# ---------------------------------------------------------------- text and phones

def plain(value: Any) -> str:
    """One line, plain text, no emoji, no formula start, no placeholder words."""
    if value is None:
        return ""
    s = str(value)
    s = re.sub(r"[\r\n\t\v\f]+", " ", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("So", "Cs", "Co", "Cn", "Cf")
                or ch in "‌")  # keep the Urdu/Persian zero-width non-joiner
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = s.lstrip("=@").strip()
    return "" if s.lower() in EMPTY_WORDS else s


def to_international(raw: str, cc: str | None) -> tuple[str, str] | None:
    """Return (full digits with country code, national digits) or None."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 6:
        return None
    if raw.strip().startswith("+"):
        full = digits
    elif digits.startswith("00"):
        full = digits[2:]
    elif cc and digits.startswith("0"):
        full = cc + digits.lstrip("0")
    elif cc and digits.startswith(cc) and len(digits) >= len(cc) + 8:
        full = digits
    elif cc:
        full = cc + digits
    else:
        return None
    if cc and full.startswith(cc):
        return full, full[len(cc):]
    return full, ""


def is_mobile(raw: str, cc: str | None) -> bool:
    if not cc:
        return False
    r = to_international(raw, cc)
    return bool(r and r[1] and r[1].startswith(MOBILE_PREFIXES.get(cc, ("~",))))


def format_phone(raw: str, cc: str | None) -> str:
    """+92 300 1234567 for Pakistani mobiles, +<cc> <national> otherwise."""
    r = to_international(raw, cc)
    if r is None:
        return plain(raw)
    full, national = r
    if cc and national:
        if cc == "92" and national.startswith("3") and len(national) == 10:
            return f"+92 {national[:3]} {national[3:]}"
        return f"+{cc} {national}"
    return "+" + full


def pick_phones(numbers: list[str], cc: str | None) -> tuple[str, list[str]]:
    """Main phone (a mobile if there is one) plus the other unique numbers."""
    seen, unique = set(), []
    for n in numbers:
        if not n:
            continue
        key = re.sub(r"\D", "", n)[-9:]
        if key and key not in seen:
            seen.add(key)
            unique.append(n)
    if not unique:
        return "", []
    mobiles = [n for n in unique if is_mobile(n, cc)]
    main = mobiles[0] if mobiles else unique[0]
    return format_phone(main, cc), [format_phone(n, cc) for n in unique if n != main]


# ---------------------------------------------------------------- one row

def _host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.").removeprefix("m.")


def is_social(url: str) -> bool:
    h = _host(url)
    social = {x for hosts in SOCIAL_HOSTS.values() for x in hosts} | {"linktr.ee", "google.com", "goo.gl", "g.page"}
    return any(h == s or h.endswith("." + s) for s in social)


def pretty_category(cat: str | None) -> str:
    if not cat:
        return ""
    if ":" in cat and " " not in cat:  # OSM style "amenity:fast_food"
        cat = cat.split(":", 1)[1].replace("_", " ").capitalize()
    return plain(cat)


def city_only(row: dict[str, Any]) -> str:
    city = plain(row.get("city"))
    return city.split(",")[0].strip() if city else ""


def to_row(b: dict[str, Any], cc: str | None) -> list[Any]:
    socials = json.loads(b.get("socials") or "{}")
    others = json.loads(b.get("other_phones") or "[]")
    main, rest = pick_phones([b.get("phone") or ""] + others, cc)

    email = ""
    if (b.get("email_status") or "") not in BAD_EMAIL_STATUS:
        email = plain(b.get("email")).lower()
    if not email:
        for e in json.loads(b.get("emails") or "[]"):
            email = plain(e).lower()
            break

    site = plain(b.get("website"))
    if site and is_social(site):
        socials.setdefault("facebook" if "facebook" in _host(site) else "other", site)
        site = ""
    if not site:
        site = plain(socials.get("facebook") or socials.get("instagram") or "")

    rating = b.get("rating")
    reviews = b.get("reviews")
    return [
        plain(b.get("name")),
        pretty_category(b.get("category")),
        city_only(b),
        plain(b.get("address")),
        main,
        " ; ".join(rest),
        email,
        site,
        "",  # Owner: only filled from a public source; we have none, so it stays empty (never guessed)
        float(rating) if rating not in (None, "") else "",
        int(reviews) if reviews not in (None, "") else "",
        plain(b.get("maps_url")),
    ]


def dedupe_key(row: list[Any]) -> tuple[str, str]:
    name = db.norm_name(str(row[0]))
    phone = re.sub(r"\D", "", str(row[4]))[-9:]
    return name, phone


# ---------------------------------------------------------------- file

def _read_existing(path: Path) -> tuple[list[str], list[list[Any]]]:
    if not path.exists():
        return [], []
    if path.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True)
        try:
            rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        finally:
            wb.close()  # Windows keeps the file locked otherwise, and the save would fail
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    if not rows:
        return [], []
    header = [str(h or "").strip() for h in rows[0]]
    while header and not header[-1]:
        header.pop()
    if header not in (HEADERS, HEADERS + EXTRA):
        raise SystemExit(f"{path} has different headers, so new rows were not added. Use a new file name.")
    n = len(header)
    return header, [(["" if v is None else v for v in r] + [""] * n)[:n]
                    for r in rows[1:] if any(str(v or "").strip() for v in r)]


def has_own_website(website: str) -> bool:
    return bool(website) and not is_social(website)


def fill_messages(rows: list[list[Any]], sender: str, llm: str | None = None, overwrite: bool = False,
                  progress=None) -> int:
    """Rows must have the 14 columns. Fills 'Has website' always, 'Message' when empty (or overwrite)."""
    from . import messages
    done = 0
    for i, r in enumerate(rows):
        name, cat, city, website, rating, reviews = r[0], r[1], r[2], str(r[7] or ""), r[9], r[10]
        own = has_own_website(website)
        r[12] = "Yes" if own else "No"
        if str(r[13] or "").strip() and not overwrite:
            continue
        draft = messages.template(str(name), str(cat), str(city), rating, reviews, website if own else "", sender)
        if llm:
            facts = {"business": name, "category": cat, "city": city, "rating": rating, "reviews": reviews,
                     "has_own_website": own, "sender": sender}
            draft = messages.with_local_model(facts, draft, llm)
        r[13] = plain(messages.tidy(draft))
        done += 1
        if progress and done % 25 == 0:
            progress(f"messages written: {done}")
    return done


def write(con, out: str, *, cc: str | None = None, source: str | None = None, category: str | None = None,
          city: str | None = None, query: str | None = None, min_score: int | None = None,
          with_message: bool = False, sender: str = "our team", llm: str | None = None) -> dict[str, Any]:
    where = ["COALESCE(closed,'') != 'permanent'"]
    args: list[Any] = []
    if source:
        where.append("sources LIKE ?"); args.append(f'%"{source}"%')
    if category:
        where.append("(category LIKE ? OR query LIKE ?)"); args += [f"%{category}%", f"%{category}%"]
    if city:
        where.append("(city LIKE ? OR address LIKE ?)"); args += [f"%{city}%", f"%{city}%"]
    if query:
        where.append("query LIKE ?"); args.append(f"%{query}%")
    if min_score is not None:
        where.append("COALESCE(score,0) >= ?"); args.append(min_score)
    sql = f"SELECT * FROM businesses WHERE {' AND '.join(where)} ORDER BY reviews DESC, name"
    new_rows = [to_row(dict(r), cc) for r in con.execute(sql, args)]

    path = Path(out)
    header, existing = _read_existing(path)
    if header == HEADERS + EXTRA:
        with_message = True
    keys = {dedupe_key(r) for r in existing}
    added = []
    for r in new_rows:
        if not r[0]:
            continue
        k = dedupe_key(r)
        if k in keys:
            continue
        keys.add(k)
        added.append(r)
    rows = existing + added
    headers = HEADERS + EXTRA if with_message else HEADERS
    written = 0
    if with_message:
        rows = [(list(r) + ["", ""])[:len(headers)] for r in rows]
        written = fill_messages(rows, sender, llm)
    save(path, headers, rows)
    return {"file": str(path.resolve()), "rows_in_file": len(rows), "added_now": len(added),
            "already_in_file": len(new_rows) - len(added), "messages_written": written}


def save(path: Path, headers: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".xlsx":
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Businesses"
        ws.append(headers)
        for r in rows:
            r = list(r)
            for i in (9, 10):  # Rating, Reviews stay numbers
                try:
                    r[i] = (float(r[i]) if i == 9 else int(float(r[i]))) if str(r[i]).strip() != "" else None
                except ValueError:
                    r[i] = None
            ws.append([None if v == "" else v for v in r])
        text_cols = "ABCDEFGHL" + ("MN" if len(headers) > len(HEADERS) else "")
        for col in text_cols:  # text columns, so Excel never turns phones into numbers
            for cell in ws[col][1:]:
                cell.number_format = "@"
        widths = [32, 22, 14, 40, 18, 28, 28, 32, 18, 8, 9, 50, 12, 90]
        for i, w in enumerate(widths[:len(headers)]):
            ws.column_dimensions[chr(65 + i)].width = w
        ws.freeze_panes = "A2"
        tmp = path.with_suffix(".tmp.xlsx")
        wb.save(tmp)
        tmp.replace(path)
    else:
        tmp = path.with_suffix(".tmp.csv")
        with tmp.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerows(rows)
        tmp.replace(path)


def refresh_messages(out: str, sender: str, llm: str | None = None, overwrite: bool = False, progress=None) -> dict:
    """Add or rewrite the Has website and Message columns of an existing sheet file."""
    path = Path(out)
    header, rows = _read_existing(path)
    if not header:
        raise SystemExit(f"{path} not found or empty")
    rows = [(list(r) + ["", ""])[:len(HEADERS) + 2] for r in rows]
    n = fill_messages(rows, sender, llm, overwrite, progress)
    save(path, HEADERS + EXTRA, rows)
    return {"file": str(path.resolve()), "rows": len(rows), "messages_written": n}
