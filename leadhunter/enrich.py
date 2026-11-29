"""Website enrichment and email checks.

enrich_one: visit a business's own website (home page plus up to three
contact or about pages on the same site), respecting robots.txt, and pull
public emails, phones, social links and tech signals.

verify_email: syntax, role address, disposable domain and MX lookup over
DNS-over-HTTPS. No SMTP probing of mailboxes.
"""

from __future__ import annotations

import json
import time
import urllib.parse
from typing import Any

from . import db, extract, net

ROLE_PREFIXES = ("info", "contact", "hello", "sales", "support", "admin", "office", "enquiries", "inquiry", "booking")
FREE_MAIL = ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com", "proton.me")
DISPOSABLE = ("mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com", "trashmail.com")

_mx_cache: dict[str, bool | None] = {}


def plan(con, only_missing: bool = True, min_score: int | None = None) -> list[dict[str, Any]]:
    sql = "SELECT id FROM businesses WHERE website IS NOT NULL AND website != ''"
    if only_missing:
        sql += " AND enriched_at IS NULL"
    if min_score is not None:
        sql += f" AND COALESCE(score,0) >= {int(min_score)}"
    return [{"business_id": r["id"]} for r in con.execute(sql)]


def enrich_one(con, payload: dict[str, Any], requeue=None) -> int:
    row = con.execute("SELECT * FROM businesses WHERE id=?", (payload["business_id"],)).fetchone()
    if row is None or not row["website"]:
        return 0
    url = row["website"]
    pages: list[tuple[str, str]] = []
    try:
        status, final, html = net.fetch(url, check_robots=True, public_only=True, retries=1, timeout=12)
        if status < 400:
            pages.append((final, html))
            for link in extract.same_site_contact_links(html, final):
                try:
                    s2, f2, h2 = net.fetch(link, check_robots=True, public_only=True, retries=0, timeout=10)
                    if s2 < 400:
                        pages.append((f2, h2))
                except (net.Blocked, ConnectionError, ValueError):
                    continue
    except (net.Blocked, ConnectionError, ValueError) as e:
        db.update_business(con, row["id"], enriched_at=time.time(), tech={"site_error": str(e)[:80]})
        return 0

    found_emails = json.loads(row["emails"] or "[]")
    found_phones: list[str] = []
    all_links: list[str] = []
    tech: dict[str, Any] = {}
    for final, html in pages:
        for e in extract.emails(html):
            if e not in found_emails:
                found_emails.append(e)
        found_phones += [p for p in extract.phones(html) if p not in found_phones]
        all_links += extract.links(html, final)
        tech.update(extract.tech(html))
    if pages:
        tech["https"] = pages[0][0].startswith("https://")
        tech["mobile_viewport"] = 'name="viewport"' in pages[0][1].lower()
    socials = {**json.loads(row["socials"] or "{}"), **extract.socials(all_links)}

    site_host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    found_emails.sort(key=lambda e: (not e.endswith("@" + site_host), e.split("@")[1] in FREE_MAIL))
    fields: dict[str, Any] = {
        "emails": found_emails, "socials": socials, "tech": tech, "enriched_at": time.time(),
    }
    if found_emails and not row["email"]:
        fields["email"] = found_emails[0]
    main = row["phone"]
    if found_phones and not main:
        main = found_phones[0]
        fields["phone"] = main
        fields["norm_phone"] = db.norm_phone(main)
    if found_phones:
        seen = {db.norm_phone(main)}
        others = json.loads(row["other_phones"] or "[]") if "other_phones" in row.keys() else []
        seen |= {db.norm_phone(p) for p in others}
        for p in found_phones:
            if db.norm_phone(p) not in seen:
                others.append(p)
                seen.add(db.norm_phone(p))
        fields["other_phones"] = others
    db.update_business(con, row["id"], **fields)
    return len(found_emails)


def has_mx(domain: str) -> bool | None:
    if domain in _mx_cache:
        return _mx_cache[domain]
    try:
        data = net.get_json(f"https://dns.google/resolve?name={urllib.parse.quote(domain)}&type=MX", retries=1)
        ok: bool | None = bool(data.get("Answer")) if data.get("Status") == 0 else False
    except Exception:
        ok = None  # unknown, do not mark invalid
    _mx_cache[domain] = ok
    return ok


def verify_email(email: str) -> str:
    """Return one of: invalid, disposable, no_mx, unknown, valid_role, valid_free, valid."""
    if not email or not extract.EMAIL_RX.fullmatch(email):
        return "invalid"
    local, domain = email.lower().rsplit("@", 1)
    if domain in DISPOSABLE:
        return "disposable"
    mx = has_mx(domain)
    if mx is False:
        return "no_mx"
    if mx is None:
        return "unknown"
    if domain in FREE_MAIL:
        return "valid_free"
    if local.split(".")[0].split("+")[0] in ROLE_PREFIXES:
        return "valid_role"
    return "valid"


def verify_all(con, only_missing: bool = True) -> dict[str, int]:
    sql = "SELECT id, email FROM businesses WHERE email IS NOT NULL AND email != ''"
    if only_missing:
        sql += " AND email_status IS NULL"
    counts: dict[str, int] = {}
    for r in con.execute(sql).fetchall():
        status = verify_email(r["email"])
        db.update_business(con, r["id"], email_status=status)
        counts[status] = counts.get(status, 0) + 1
    return counts
