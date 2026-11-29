"""YouTube channel finder through the official YouTube Data API v3.

Finds channels for a topic and region, with subscriber and video counts
and any business email or links the channel put in its public description.

Setup: create an API key in Google Cloud (YouTube Data API v3) and set
YOUTUBE_API_KEY. Each search costs 100 quota units out of 10,000 a day.
"""

from __future__ import annotations

import os
import re
import urllib.parse

from .. import db, net
from ..extract import emails, socials

API = "https://www.googleapis.com/youtube/v3"
URL_RX = re.compile(r"https?://[^\s)\"']+")


def _key() -> str:
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise SystemExit("Set YOUTUBE_API_KEY (see docs/SETUP.md).")
    return key


def search(con, query: str, region: str | None = None, pages: int = 2) -> tuple[int, int]:
    ids: list[str] = []
    token = None
    for _ in range(pages):
        params = {"part": "snippet", "type": "channel", "q": query, "maxResults": 50, "key": _key()}
        if region:
            params["regionCode"] = region.upper()
        if token:
            params["pageToken"] = token
        data = net.get_json(f"{API}/search?{urllib.parse.urlencode(params)}")
        ids += [it["snippet"]["channelId"] for it in data.get("items", [])]
        token = data.get("nextPageToken")
        if not token:
            break
    new = 0
    for i in range(0, len(ids), 50):
        params = {"part": "snippet,statistics", "id": ",".join(ids[i:i + 50]), "key": _key()}
        data = net.get_json(f"{API}/channels?{urllib.parse.urlencode(params)}")
        for ch in data.get("items", []):
            sn, st = ch["snippet"], ch.get("statistics", {})
            desc = sn.get("description", "")
            urls = URL_RX.findall(desc)
            rec = {
                "source": "youtube", "external_id": ch["id"], "query": query,
                "title": sn.get("title"), "url": f"https://www.youtube.com/channel/{ch['id']}",
                "author": sn.get("customUrl"), "community": sn.get("country"),
                "text": desc[:4000], "links": urls[:20], "emails": emails(desc),
                "metrics": {
                    "subscribers": int(st.get("subscriberCount", 0) or 0),
                    "videos": int(st.get("videoCount", 0) or 0),
                    "views": int(st.get("viewCount", 0) or 0),
                    "socials": socials(urls),
                },
                "intent_score": None, "intent_reasons": None, "posted_at": None,
            }
            if db.upsert_signal(con, rec):
                new += 1
    return len(ids), new
