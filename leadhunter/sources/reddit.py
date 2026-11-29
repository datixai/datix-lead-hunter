"""Reddit intent finder through the official Reddit API (OAuth, app-only).

Finds posts where people ask for a service ("looking for a web developer",
"can anyone recommend an accountant"), scores the buying intent and saves
them as signals. It reads public posts only and never posts or messages.

Setup: create a "script" app at https://www.reddit.com/prefs/apps and set
REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET. Follow Reddit's Data API terms.
"""

from __future__ import annotations

import base64
import os
import re
import time
import urllib.parse
from typing import Any

from .. import USER_AGENT, db, net
from ..extract import emails, links

net.LIMITER.set_gap("oauth.reddit.com", 1.0)  # Reddit allows 100 requests a minute

INTENT_PATTERNS = [
    (r"\b(looking for|searching for|in search of)\b", 25, "looking for"),
    (r"\b(recommend|recommendations?|suggest(ion)?s?)\b", 15, "asks for recommendation"),
    (r"\b(need|needs|needed) (a|an|some|help)\b", 20, "states a need"),
    (r"\b(hire|hiring|\[hiring\]|freelancer|agency|contractor|consultant)\b", 25, "hiring language"),
    (r"\b(budget|quote|pricing|how much (does|would|should))\b", 15, "talks about budget"),
    (r"\b(alternative to|switch(ing)? from|replace)\b", 10, "looking to switch"),
    (r"\b(anyone know|does anyone|who can)\b", 10, "open question"),
    (r"\b(asap|urgent|this week|deadline)\b", 10, "urgency"),
]
NEGATIVE = [(r"\b(for hire|\[for hire\]|i am a freelancer|my services|offering)\b", -40, "is a seller, not a buyer")]


def intent(text: str) -> tuple[int, list[str]]:
    score, reasons = 0, []
    low = text.lower()
    for rx, pts, why in INTENT_PATTERNS + NEGATIVE:
        if re.search(rx, low):
            score += pts
            reasons.append(why)
    return max(0, min(100, score)), reasons


_token: dict[str, Any] = {}


def _auth() -> str:
    if _token.get("exp", 0) > time.time() + 60:
        return _token["value"]
    cid, secret = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    if not cid or not secret:
        raise SystemExit("Set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET (see docs/SETUP.md).")
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    status, _, text = net.fetch(
        "https://www.reddit.com/api/v1/access_token", method="POST",
        data=b"grant_type=client_credentials",
        headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
    )
    import json
    data = json.loads(text)
    if "access_token" not in data:
        raise SystemExit(f"Reddit auth failed: {text[:200]}")
    _token.update(value=data["access_token"], exp=time.time() + data.get("expires_in", 3600))
    return _token["value"]


def search(con, query: str, subreddit: str | None = None, timeframe: str = "month", limit: int = 250) -> tuple[int, int]:
    """Returns (posts_seen, new_signals)."""
    path = f"/r/{subreddit}/search" if subreddit else "/search"
    params = {"q": query, "sort": "new", "t": timeframe, "limit": 100, "type": "link"}
    if subreddit:
        params["restrict_sr"] = "1"
    seen = new = 0
    after = None
    while seen < limit:
        if after:
            params["after"] = after
        url = f"https://oauth.reddit.com{path}?{urllib.parse.urlencode(params)}"
        data = net.get_json(url, headers={"Authorization": f"Bearer {_auth()}", "User-Agent": USER_AGENT})
        children = data.get("data", {}).get("children", [])
        if not children:
            break
        for c in children:
            p = c["data"]
            seen += 1
            text = f"{p.get('title', '')}\n{p.get('selftext', '')}"
            score, reasons = intent(text)
            body = p.get("selftext", "") or ""
            rec = {
                "source": "reddit", "external_id": p["name"], "query": query,
                "title": p.get("title"), "url": "https://www.reddit.com" + p.get("permalink", ""),
                "author": p.get("author"), "community": p.get("subreddit_name_prefixed"),
                "text": body[:4000], "links": links(body)[:20], "emails": emails(body),
                "metrics": {"upvotes": p.get("ups"), "comments": p.get("num_comments")},
                "intent_score": score, "intent_reasons": ", ".join(reasons),
                "posted_at": p.get("created_utc"),
            }
            if db.upsert_signal(con, rec):
                new += 1
        after = data.get("data", {}).get("after")
        if not after:
            break
    return seen, new
