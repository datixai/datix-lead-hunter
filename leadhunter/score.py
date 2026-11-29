"""Lead scoring. A lead is scored for what YOU sell (the offer profile),
so "no website" is a great sign for a web agency and a bad one for an SEO
tool. Each score keeps its reasons so a human can see why.
"""

from __future__ import annotations

import json
from typing import Any, Callable

# Reachability: can we contact this business at all?
def _reach(b: dict[str, Any]) -> tuple[int, list[str]]:
    pts, why = 0, []
    st = b.get("email_status") or ""
    if b.get("email") and st.startswith("valid"):
        pts += 25 if st == "valid" else 18
        why.append(f"email {st}")
    elif b.get("email"):
        pts += 8
        why.append("email unchecked")
    if b.get("phone"):
        pts += 12
        why.append("phone")
    if b["socials"].get("whatsapp"):
        pts += 5
        why.append("whatsapp")
    return pts, why


# Quality: is it an active, real business worth the effort?
def _quality(b: dict[str, Any]) -> tuple[int, list[str]]:
    pts, why = 0, []
    reviews = b.get("reviews") or 0
    if reviews >= 100:
        pts += 15; why.append(f"{reviews} reviews")
    elif reviews >= 20:
        pts += 10; why.append(f"{reviews} reviews")
    elif reviews >= 5:
        pts += 5
    if (b.get("rating") or 0) >= 4.3:
        pts += 5; why.append(f"rating {b['rating']}")
    if len(b["socials"]) >= 2:
        pts += 5; why.append("active on social")
    return pts, why


def _need_website(b):
    t = b["tech"]
    if not b.get("website"):
        return 40, ["no website"]
    pts, why = 0, []
    if t.get("site_error"):
        pts += 30; why.append("website broken")
    if t.get("https") is False:
        pts += 10; why.append("no https")
    if t.get("mobile_viewport") is False:
        pts += 15; why.append("not mobile friendly")
    if t.get("wix") or t.get("squarespace"):
        pts += 5; why.append("site builder")
    return pts, why


def _need_ads(b):
    t = b["tech"]
    if not b.get("website"):
        return 5, []
    pts, why = 0, []
    if not t.get("meta_pixel"):
        pts += 15; why.append("no Meta pixel")
    if not (t.get("google_analytics") or t.get("google_tag_manager")):
        pts += 15; why.append("no analytics")
    if not t.get("google_ads"):
        pts += 10; why.append("no Google Ads tag")
    return pts, why


def _need_ai(b):
    t = b["tech"]
    pts, why = 0, []
    if b.get("website") and not t.get("chat_widget"):
        pts += 20; why.append("no chat or AI assistant")
    if b.get("website") and not t.get("booking_widget"):
        pts += 10; why.append("no online booking")
    if (b.get("reviews") or 0) >= 50:
        pts += 10; why.append("busy enough to automate")
    return pts, why


def _need_social(b):
    s = b["socials"]
    missing = [k for k in ("instagram", "facebook", "tiktok") if k not in s]
    return 10 * len(missing), [f"no {m}" for m in missing]


OFFERS: dict[str, Callable[[dict[str, Any]], tuple[int, list[str]]]] = {
    "website": _need_website,
    "ads": _need_ads,
    "ai": _need_ai,
    "social": _need_social,
    "general": lambda b: (0, []),
}


def score_business(b: dict[str, Any], offer: str = "general") -> tuple[int, list[str]]:
    b = dict(b)
    for k in ("socials", "tech"):
        b[k] = json.loads(b.get(k) or "{}") if isinstance(b.get(k), (str, type(None))) else b[k]
    total, reasons = 0, []
    for part in (_reach, _quality, OFFERS[offer]):
        p, w = part(b)
        total += p
        reasons += w
    return max(0, min(100, total)), reasons


def score_all(con, offer: str = "general") -> int:
    if offer not in OFFERS:
        raise SystemExit(f"Unknown offer '{offer}'. Choose from: {', '.join(OFFERS)}")
    rows = con.execute("SELECT * FROM businesses").fetchall()
    con.execute("BEGIN IMMEDIATE")
    for r in rows:
        s, why = score_business(dict(r), offer)
        con.execute("UPDATE businesses SET score=?, score_reasons=? WHERE id=?", (s, "; ".join(why), r["id"]))
    con.execute("COMMIT")
    return len(rows)
