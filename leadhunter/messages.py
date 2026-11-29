"""First-contact messages, one per business, built from facts we really have
(name, category, city, rating, reviews, website or not). Never invents
anything. Two modes:

- template (default): instant, free, no AI.
- local model: rewrites the template with an Ollama model on this machine
  (for example `--llm ollama:llama3.1`). Only the business facts are sent,
  and only to localhost.

Nothing is ever sent to the businesses: these are drafts for a human (or an
outreach app such as Piyam) to review and send.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

GROUPS = [
    (("restaurant", "cafe", "bakery", "sweet", "food", "pizza", "burger", "tea", "dhaba", "biryani"),
     "food", "an online menu with WhatsApp ordering and a page that turns Google searches into orders"),
    (("hotel", "guest house", "guesthouse", "resort", "motel", "lodge", "hostel"),
     "stay", "a booking page with room photos and direct WhatsApp bookings, so guests do not need a middleman"),
    (("hospital", "clinic", "doctor", "dentist", "dental", "medical", "laboratory", "lab", "pharmacy",
      "chemist", "physio", "veterinar", "health"),
     "health", "online appointment booking and automatic WhatsApp reminders for patients"),
    (("school", "college", "academy", "institute", "university", "tuition", "coaching", "education"),
     "education", "an admissions page, online forms and a simple portal for results and fee updates"),
    (("salon", "barber", "beauty", "parlour", "parlor", "spa", "gym", "fitness"),
     "care", "online booking with WhatsApp reminders and a gallery of your work"),
    (("real estate", "property", "estate agent", "builder", "construction", "architect", "marble",
      "building material", "cement"),
     "property", "a listings website and a lead form that sends every enquiry straight to WhatsApp"),
    (("car", "motor", "auto", "tyre", "tire", "workshop", "mechanic", "petrol", "fuel", "bike"),
     "auto", "a service booking page and WhatsApp updates when the vehicle is ready"),
    (("lawyer", "advocate", "law", "accountant", "tax", "insurance", "consult", "bank", "finance"),
     "professional", "a professional website with a contact form that brings in new clients"),
    (("travel", "tour", "transport", "courier", "cargo"),
     "travel", "a website with your packages and instant WhatsApp enquiries"),
    (("wedding", "marquee", "banquet", "event", "photograph", "studio", "printing", "press", "tailor",
      "boutique"),
     "services", "a portfolio website and an easy booking form for new customers"),
]
DEFAULT_PITCH = "an online catalogue with WhatsApp ordering, so nearby customers can find and buy from you online"


def _group(category: str) -> tuple[str, str]:
    c = (category or "").lower()
    for words, group, pitch in GROUPS:
        if any(w in c for w in words):
            return group, pitch
    return "shop", DEFAULT_PITCH


def template(name: str, category: str, city: str, rating, reviews, website: str, sender: str) -> str:
    _, pitch = _group(category)
    where = f" in {city}" if city else ""
    try:
        good = float(rating) >= 4.0 and int(float(reviews)) >= 10
    except (TypeError, ValueError):
        good = False
    praise = f" Your {float(rating):.1f} star rating from {int(float(reviews))} reviews shows customers trust you." if good else ""
    own_site = website and not any(s in website for s in ("facebook.", "instagram.", "fb.", "wa.me"))
    if own_site:
        site_line = f"I also saw your website, and we can add {pitch} to it."
    else:
        site_line = f"I noticed {name} does not have its own website yet. We can build one with {pitch}."
    return (f"Assalam o Alaikum! I found {name} on Google Maps{where}.{praise} {site_line} "
            f"We are {sender}. Can I send you a few examples of our work? "
            f"If you are not interested, reply 'no' and we will not message again.")


def with_local_model(facts: dict, draft: str, llm: str) -> str:
    """Rewrite a draft with a local Ollama model. Falls back to the draft on any error."""
    kind, _, model = llm.partition(":")
    if kind != "ollama" or not model:
        raise SystemExit("--llm must look like ollama:<model>, for example ollama:llama3.1")
    prompt = (
        "Rewrite this first-contact WhatsApp message to a local business so it sounds personal and natural. "
        "Use ONLY these facts, never invent anything (no owner names, no prices, no claims). "
        "Keep it under 70 words, plain text, one paragraph, no emoji, keep the opt-out sentence.\n"
        f"Facts: {json.dumps(facts, ensure_ascii=False)}\nDraft: {draft}\nMessage:"
    )
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0.4}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.loads(r.read()).get("response", "").strip()
    except Exception:
        return draft
    text = " ".join(text.split()).strip('"')
    return text if 20 <= len(text) <= 700 else draft
