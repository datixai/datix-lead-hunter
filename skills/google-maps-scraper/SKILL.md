---
name: google-maps-scraper
description: Search Google Maps for businesses in every city and town of an area and save names, ratings, review counts, categories, addresses, phones and websites. Opt-in, needs Playwright and the user's explicit acceptance that it breaks Google's Terms of Service. Use when the user wants Google ratings and reviews, or Google Maps data specifically.
---

# Google Maps scraper (opt-in)

**Before you run this, tell the user that automated scraping of Google Maps is against Google's Terms of Service, and get their OK.** Only then pass `--accept-google-tos`. For bulk coverage, prefer `osm-country-scraper` and use this one to add Google data.

## Setup

```
pip install playwright
python -m playwright install chromium
```

## How it scales

- The plan finds every city and town in the area from OpenStreetMap, then makes one search task per town and query ("dentist near Mirpur").
- When a search returns a full list (about 120 results, Google's limit), the task zooms in and searches the four quarters again. This is the deep scan.
- The same place found in two searches is stored once (by Google place id).

## Steps

1. Plan the job:
   ```
   leadhunter plan gmaps --area "<place>" --query "dentist,dental clinic" --places city,town --accept-google-tos
   ```
   Add `--max-places 20` to search only the 20 biggest towns first.
2. Run it:
   ```
   leadhunter work --job <id> --workers 1
   ```
   Options:
   - `--details` opens each place for its phone and website. This is slower.
   - `--headed` shows the browser.

   Keep workers at 1 or 2.
3. If the output says Google blocked the machine, stop. Do not retry straight away and do not suggest proxies. Wait a few hours, then run `leadhunter retry --job <id>` and work again.

## Not done on purpose

There are no proxy rotation, CAPTCHA solving, fingerprint spoofing or login features. On the EU consent page it picks "Reject all".
