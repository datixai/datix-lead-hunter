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

## One clean sheet in one go (for outreach tools and spreadsheets)

```
leadhunter maps-sheet --search "restaurants" --area "Kotli, Pakistan" --phone-cc 92 --out leads/kotli-restaurants.xlsx --accept-google-tos
```

The command does four things:
1. Searches Google Maps.
2. Opens each place to get its phone, website, category and address.
3. Visits each business website for emails and extra phones.
4. Writes one table with exactly these headers:

`Business name,Category,City,Address,Phone,Other phones,Email,Website,Owner,Rating,Reviews,Maps link`

The table follows these rules:
- One row per business. A business with the same name and phone appears only once.
- Permanently closed places are skipped.
- Missing data leaves the cell empty. It never says "N/A".
- Each value stays on one line, in plain text, with no emoji and no formulas.
- Phone holds one number in international form (`+92 300 1234567`), a mobile if there is one. Other numbers go in Other phones, separated by ` ; `.
- Website holds the business's own site only. A Facebook or Instagram page goes there only when there is no site.
- Email comes from the listing or the business website and is never guessed.
- Owner is always left empty, because no public source gives owner names reliably.

Running it again with the same `--out` adds only new businesses to that same file. Prefer `.xlsx`: its phone cells are stored as text. Some Excel versions read a CSV cell that starts with `+` as a formula.

### Every business in a whole state, with a message per business

```
leadhunter maps-sheet --search all --area "<state, country>" --places city,town,village --towns-pbf <country>.osm.pbf --phone-cc <code> --with-message --sender "<who you are>" --out leads/<state>.xlsx --accept-google-tos --plan-only
```

How it works:
- `--search all` runs about 50 everyday business types in every city and town, and 5 broad searches in every village.
- `--towns-pbf` takes the town list from an offline Geofabrik file. Use it when the live servers are down.
- `--plan-only` shows the number of searches. Remove it to start.
- Running the same command again resumes the job.
- `--with-message` adds two columns: `Has website` (Yes or No) and `Own message`. The message is a template built from that business's real facts and costs no AI.
- To rewrite the messages later with a local model: `leadhunter messages --file leads/<state>.xlsx --sender "<who you are>" --llm ollama:<model> --overwrite`.
- Set `LEADHUNTER_BROWSER=chrome` (or `msedge`) to use the installed browser instead of downloading Chromium.
