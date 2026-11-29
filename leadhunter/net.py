"""Polite HTTP: one honest User-Agent, per-host rate limits, robots.txt,
size and time caps, public-address guard and stop-on-block.

Nothing here hides the client or tries to get past a block. When a site
says no (429, 403, a CAPTCHA page), we back off and then give up.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from typing import Any

from . import USER_AGENT

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 15


class Blocked(Exception):
    """The remote site refused us. Stop, do not retry harder."""


class RateLimiter:
    """Minimum gap between requests to the same host, shared by all threads."""

    def __init__(self, default_gap: float = 1.0):
        self.default_gap = default_gap
        self.gaps: dict[str, float] = {}
        self.last: dict[str, float] = {}
        self.lock = threading.Lock()

    def set_gap(self, host: str, gap: float) -> None:
        self.gaps[host] = gap

    def wait(self, host: str) -> None:
        with self.lock:
            gap = self.gaps.get(host, self.default_gap)
            now = time.monotonic()
            ready = self.last.get(host, 0) + gap
            self.last[host] = max(now, ready)
        if ready > now:
            time.sleep(ready - now)


LIMITER = RateLimiter()
# Public services ask for at most 1 request per second (Nominatim) or less.
LIMITER.set_gap("nominatim.openstreetmap.org", 1.1)
for _h in ("overpass-api.de", "overpass.kumi.systems", "overpass.private.coffee"):
    LIMITER.set_gap(_h, 2.0)

_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_robots_lock = threading.Lock()


def is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def robots_allowed(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    with _robots_lock:
        if base not in _robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    rp.parse(resp.read(200_000).decode("utf-8", "ignore").splitlines())
                _robots[base] = rp
            except Exception:
                _robots[base] = None  # no robots.txt: allowed
        rp = _robots[base]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def fetch(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    check_robots: bool = False,
    public_only: bool = False,
    retries: int = 2,
    timeout: float = TIMEOUT,
) -> tuple[int, str, str]:
    """Return (status, final_url, text). Raises Blocked when refused."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError(f"unsupported URL: {url}")
    host = parts.hostname or ""
    if public_only and not is_public_host(host):
        raise ValueError(f"refusing non-public host: {host}")
    if check_robots and not robots_allowed(url):
        raise Blocked(f"robots.txt disallows {url}")
    hdrs = {"User-Agent": USER_AGENT, "Accept-Language": "en"}
    hdrs.update(headers or {})
    backoff = 5.0
    for attempt in range(retries + 1):
        LIMITER.wait(host)
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(MAX_BYTES)
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.status, resp.geturl(), body.decode(charset, "ignore")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries:
                wait = float(e.headers.get("Retry-After") or backoff)
                time.sleep(min(wait, 120))
                backoff *= 3
                continue
            if e.code in (403, 429):
                raise Blocked(f"{host} returned {e.code}") from None
            body = e.read(MAX_BYTES).decode("utf-8", "ignore") if e.fp else ""
            return e.code, url, body
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt < retries:
                time.sleep(backoff)
                backoff *= 2
                continue
            raise ConnectionError(f"{host}: {e}") from None
    raise ConnectionError(f"{host}: gave up")


def get_json(url: str, **kw: Any) -> Any:
    status, _, text = fetch(url, headers={"Accept": "application/json", **kw.pop("headers", {})}, **kw)
    if status >= 400:
        raise ConnectionError(f"HTTP {status} from {url}: {text[:200]}")
    return json.loads(text)
