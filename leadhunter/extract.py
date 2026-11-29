"""Pull contact details and tech signals out of HTML or plain text."""

from __future__ import annotations

import html
import re
import urllib.parse

EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}")
OBFUSCATED_RX = re.compile(
    r"([A-Za-z0-9._%+\-]+)\s*[\[(]\s*at\s*[\])]\s*([A-Za-z0-9\-]+(?:\s*[\[(]\s*dot\s*[\])]\s*[A-Za-z0-9\-]+)+)", re.I
)
DOT_RX = re.compile(r"\s*[\[(]\s*dot\s*[\])]\s*", re.I)
CFEMAIL_RX =re.compile(r'data-cfemail="([0-9a-fA-F]+)"')
TEL_RX = re.compile(r'href=["\']tel:([^"\']+)["\']', re.I)
MAILTO_RX = re.compile(r'href=["\']mailto:([^"\'?]+)', re.I)
HREF_RX = re.compile(r'href=["\']([^"\'#]+)["\']', re.I)

JUNK_EMAIL_PARTS = (
    "example.", "sentry", "wixpress", "domain.com", "yourname", "email.com", "@2x", "u003e",
    "noreply", "no-reply", "godaddy", "schema.org", "w3.org",
)
JUNK_EMAIL_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")

SOCIAL_HOSTS = {
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.com"),
    "linkedin": ("linkedin.com",),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "x": ("twitter.com", "x.com"),
    "whatsapp": ("wa.me", "api.whatsapp.com"),
    "pinterest": ("pinterest.com",),
}
SOCIAL_SKIP = ("/sharer", "/share", "/intent/", "/plugins/", "/dialog/", "/tr?", "/embed")

TECH_SIGNS = {
    "google_analytics": (r"gtag\(|googletagmanager\.com/gtag|google-analytics\.com",),
    "google_tag_manager": (r"googletagmanager\.com/gtm\.js|GTM-[A-Z0-9]+",),
    "meta_pixel": (r"connect\.facebook\.net/[^\"']*/fbevents\.js|fbq\(",),
    "tiktok_pixel": (r"analytics\.tiktok\.com",),
    "google_ads": (r"googleadservices\.com|AW-\d{6,}",),
    "wordpress": (r"wp-content/|wp-includes/",),
    "shopify": (r"cdn\.shopify\.com",),
    "wix": (r"static\.wixstatic\.com|wix\.com",),
    "squarespace": (r"squarespace\.com",),
    "woocommerce": (r"woocommerce",),
    "chat_widget": (r"tawk\.to|intercom|crisp\.chat|livechatinc|tidio",),
    "booking_widget": (r"calendly\.com|setmore|simplybook|acuityscheduling",),
}


def decode_cfemail(hexstr: str) -> str:
    key = int(hexstr[:2], 16)
    return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))


def clean_email(e: str) -> str | None:
    e = urllib.parse.unquote(e).strip().strip(".").lower()
    if not EMAIL_RX.fullmatch(e):
        return None
    if any(p in e for p in JUNK_EMAIL_PARTS) or e.endswith(JUNK_EMAIL_SUFFIX):
        return None
    return e


def emails(text: str) -> list[str]:
    found: list[str] = []
    for m in MAILTO_RX.findall(text):
        found.append(m)
    for m in CFEMAIL_RX.findall(text):
        try:
            found.append(decode_cfemail(m))
        except ValueError:
            pass
    plain = html.unescape(text)
    found += EMAIL_RX.findall(plain)
    for user, dom in OBFUSCATED_RX.findall(plain):
        dom = DOT_RX.sub(".", dom)
        found.append(user + "@" + dom)
    out: list[str] = []
    for e in found:
        c = clean_email(e)
        if c and c not in out:
            out.append(c)
    return out


def phones(text: str) -> list[str]:
    out: list[str] = []
    for t in TEL_RX.findall(text):
        t = urllib.parse.unquote(t).strip()
        if 7 <= len(re.sub(r"\D", "", t)) <= 15 and t not in out:
            out.append(t)
    return out


def links(text: str, base: str | None = None) -> list[str]:
    out = []
    for h in HREF_RX.findall(text):
        h = html.unescape(h.strip())
        if base:
            h = urllib.parse.urljoin(base, h)
        if h.startswith("http"):
            out.append(h)
    return out


def socials(urls: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for u in urls:
        host = (urllib.parse.urlsplit(u).hostname or "").lower().removeprefix("www.").removeprefix("m.")
        low = u.lower()
        if any(s in low for s in SOCIAL_SKIP):
            continue
        for name, hosts in SOCIAL_HOSTS.items():
            if name not in out and any(host == h or host.endswith("." + h) for h in hosts):
                path = urllib.parse.urlsplit(u).path.strip("/")
                if path or name == "whatsapp":
                    out[name] = u.split("?")[0] if name != "whatsapp" else u
    return out


def tech(text: str) -> dict[str, bool]:
    return {name: True for name, pats in TECH_SIGNS.items() if any(re.search(p, text, re.I) for p in pats)}


def same_site_contact_links(page_html: str, base: str, limit: int = 3) -> list[str]:
    host = urllib.parse.urlsplit(base).hostname
    words = ("contact", "about", "team", "impressum", "reach", "support", "location")
    picked: list[str] = []
    for u in links(page_html, base):
        p = urllib.parse.urlsplit(u)
        if p.hostname != host:
            continue
        if any(w in p.path.lower() for w in words) and u not in picked:
            picked.append(u)
        if len(picked) >= limit:
            break
    return picked
