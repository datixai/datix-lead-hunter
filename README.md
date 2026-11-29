# Datix Lead Hunter

**Country-scale business scraping and client hunting, built as Claude Code skills.**

Ask Claude for "every dental clinic in Bavaria without a website" or "all restaurants in Texas". Lead Hunter splits the job into tiles and towns, runs many workers (or many Claude subagents) on one shared database, then finds each business's emails and socials, checks the emails, scores every lead for what you sell, and exports to Excel or your CRM.

Free and open source (MIT). It needs no API keys for its main features.

```
leadhunter hunt --sources pbf --extract germany --area "Bavaria, Germany" --category health --offer website --out leads/bavaria-health.xlsx
```

## What is inside

| Skill | What it does | Needs |
|---|---|---|
| `lead-hunter` | The orchestrator: plans jobs, runs parallel workers and agents, ends with a report | nothing |
| `osm-country-scraper` | Every named business in a country, state or city from OpenStreetMap. Works offline from a Geofabrik country file (fastest) or through the live servers | `osmium` for offline |
| `google-maps-scraper` | Ratings, reviews, phones and websites per town, with a deep scan past the 120-result limit (opt-in) | Playwright, `--accept-google-tos` |
| `website-enricher` | Emails, phones, 8 social networks and 12 tech signals from each business site | nothing |
| `email-verifier` | Syntax, role, free and disposable checks, plus MX lookup | nothing |
| `lead-scorer` | 0 to 100 score per offer (website, ads, ai, social, general), with reasons | nothing |
| `lead-exporter` | CSV, Excel, JSON, HubSpot and Pipedrive | openpyxl for Excel |
| `reddit-intent-finder` | Posts from people asking for your service, scored for buying intent | Reddit API app |
| `youtube-channel-finder` | Channels by topic and country, with stats and public business links | YouTube API key |
| `outreach-drafter` | Personal first-contact drafts for the top leads. It never sends them | nothing |

## How it scales to a whole country

**Offline import (fastest).** It downloads the free country file from Geofabrik once and reads it on your machine. Then it keeps every business inside the real border of the country, state or city you named. There are no rate limits and no shared servers.

**Live mode (parallel agents):**

```
area -> tiles (OSM) / towns (Google Maps) -> tasks in SQLite -> N workers x M agents -> dedupe -> enrich -> verify -> score -> export
```

- **Task queue in SQLite (WAL).** `leadhunter work --job N` can run in many terminals, subagents or PCs at the same time. Each task is claimed atomically, and a stopped job resumes where it left off.
- **Self-splitting tiles.** An OpenStreetMap tile that is too dense is split into four and queued again. On Google Maps, a search that hits the result limit zooms in on its four quarters.
- **Several Overpass servers.** Queries are spread over the public servers, at most 2 at a time on each. You can also point it at your own server for unlimited runs.
- **One record per place.** Results are merged across sources by OSM id, Google place id, name plus a 300 m map cell, and phone number.

## Quick start

```
git clone https://github.com/datixai/datix-lead-hunter
cd datix-lead-hunter
powershell -File scripts\install-skills.ps1      # Windows (or: sh scripts/install-skills.sh)
leadhunter doctor
```

Then, in Claude Code: *"Use lead-hunter to find all dentists in Ontario, Canada, score them for website work and give me an Excel file."*

Or by hand:

```
leadhunter import-osm --extract netherlands --area "Netherlands" --category health   # whole country, offline
leadhunter plan enrich && leadhunter work --job 1 --workers 12
leadhunter verify
leadhunter score --offer ai
leadhunter top --limit 20
leadhunter export --out leads/pakistan-health.xlsx --min-score 40
```

Clean outreach sheet straight from Google Maps (opt-in), with 12 fixed columns, mobile numbers first and new rows added to the same file:

```
leadhunter maps-sheet --search "restaurants" --area "Austin, Texas" --phone-cc 1 --out leads/austin-restaurants.xlsx --accept-google-tos
```

See [docs/SETUP.md](docs/SETUP.md) for API keys, the plugin install and running your own Overpass server.

## Built to be polite

- One honest User-Agent.
- Rate limits per host.
- Follows robots.txt on business sites.
- Uses official APIs for Reddit and YouTube.
- Stops when a site blocks it.
- No CAPTCHA solving, proxy rotation or logins.
- Outreach is drafted for you and never sent automatically.

Read [RESPONSIBLE-USE.md](RESPONSIBLE-USE.md) before running large jobs.

## Data credits

Business data from OpenStreetMap is (c) OpenStreetMap contributors and available under the ODbL. Keep this credit when you share exports.

## Ideas we learned from

This project was inspired by these open-source projects. Ideas only: no code was copied.
- [gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper)
- [mahanaicoach/google-maps-scraper-kit](https://github.com/mahanaicoach/google-maps-scraper-kit)
- [yfe404/web-scraper](https://github.com/yfe404/web-scraper)
- [bexgboost/firecrawl-claude-code-skill](https://github.com/bexgboost/firecrawl-claude-code-skill)
- [sergebulaev/linkedin-skills](https://github.com/sergebulaev/linkedin-skills)
- [sergebulaev/facebook-skills](https://github.com/sergebulaev/facebook-skills)
- [yoanbernabeu/producthunt-skills](https://github.com/yoanbernabeu/producthunt-skills)

## Roadmap

- Offline country import from Geofabrik `.osm.pbf` extracts
- Product Hunt (official API)
- Discord, for servers you own (bot API)
- Instagram and Facebook business pages through the official Graph API
- Web dashboard for browsing leads

## License

MIT. Developed by [Datix AI](https://github.com/datixai).
