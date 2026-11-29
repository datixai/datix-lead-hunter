# Datix Lead Hunter (Datix AI)

Context file for Claude on any PC. Read this first. Update "Status", "Next steps" and the "Progress log" at the end of every work session.

## What the project is
Datix AI's public, open-source (MIT) Claude Code skill pack and Python CLI for country-scale business scraping and lead generation. It is used for Datix AI's own client hunting and published on GitHub for others.

## Status (2026-11-29)
- Done: v0.1.0.
  - CLI `leadhunter`: SQLite task queue for parallel workers, OSM Overpass source with self-splitting tiles and several Overpass servers, opt-in Google Maps source (Playwright), website enrichment, email checks, scoring by offer, export (csv, xlsx, json, hubspot, pipedrive), Reddit and YouTube official API sources.
  - 10 skills and plugin manifest.
  - Offline country import (`import-osm`): Geofabrik .osm.pbf plus real border filter (pyosmium). Added because the public Overpass servers were down or timing out during testing.
  - Docs and examples made international (the tool works for any country, state or city).
  - Pushed to GitHub as public repo datixai/datix-lead-hunter.
  - `sheet` / `maps-sheet`: fixed 12-column outreach sheet (Piyam layout), mobile-first +CC phones, skip permanently closed, dedupe by name and phone, append to the same file, optional Has website and Own message columns (template messages, optional local Ollama rewrite), `--search all` (51 business types, 5 for villages), towns from a .pbf, resume of the same job, `LEADHUNTER_BROWSER=chrome`.
- In progress: none.
- Waiting on: first live offline run (Pakistan extract, 151 MB, was downloading very slowly on the home PC, about 0.5 MB a minute). Google Maps module not yet run live (Playwright not installed). Reddit and YouTube not run live (no API keys yet).

## Key decisions
1. Open data first: OpenStreetMap is the bulk source for country and state jobs. Google Maps is opt-in (`--accept-google-tos`) because scraping it breaks Google's terms.
2. Polite by design: no CAPTCHA solving, proxy rotation, fingerprint spoofing or logins. Stop on blocks. Never auto-send outreach. See RESPONSIBLE-USE.md.
3. Core is Python standard library only. Playwright and openpyxl are optional extras.
4. CLI prints compact JSON only, so agents do not read untrusted scraped text.
5. No code copied from other repos. mahanaicoach's kit is AGPL, so ideas only.

## Folder structure
```
leadhunter/          Python package (cli, db, net, geo, categories, extract, enrich, score, export, worker)
leadhunter/sources/  osm, gmaps, reddit, youtube
skills/<name>/       SKILL.md per skill (10)
.claude-plugin/      plugin.json, marketplace.json
scripts/             install-skills.ps1 / .sh (junctions into ~/.claude/skills)
docs/SETUP.md        install, API keys, own Overpass server
tests/               offline unit tests (python -m unittest)
```

## How to set up and run
- `pip install -e .` then `leadhunter doctor`.
- Tests: `python -m unittest discover tests`.
- Example (whole state, offline): `leadhunter hunt --sources pbf --extract pakistan --area "Azad Kashmir, Pakistan" --category all --offer website --out leads/ajk.xlsx`.
- Datix AI's own runs keep their data in `leadhunter-data/` (git ignored), never in the repo.

## Known problems / risks
- Public Overpass servers can be slow, down or time out (seen 2026-11-29: 502 errors and no connection). Use `import-osm` for states and countries, or an own Overpass server.
- Google Maps selectors may change. Test after any Google UI change.
- OSM coverage in small towns (e.g. AJK villages) is thin. Google Maps adds more there.

## Next steps
1. Finish the AJK offline test: `leadhunter --db leadhunter-data/ajk.db hunt --sources pbf --extract pakistan --area "Azad Kashmir, Pakistan" --category all --offer website --out leads/ajk.xlsx` (or download the file in a browser and pass `--file`).
2. Install Playwright and run a small Google Maps test (`--max-places 3`).
3. Add Reddit and YouTube keys and run live tests.
4. Roadmap: Product Hunt API, Discord bot (own servers), Graph API for Instagram and Facebook pages, dashboard.

## Rules for this project
- No em or en dashes anywhere.
- Keep this project's files only in this folder.
- Git: commit as the local identity, no Claude attribution, ask before every push.
- Never add features that bypass blocks, CAPTCHAs or logins.

## Progress log
- 2026-11-29: v0.1.0 built. Researched gosom, mahanaicoach, yfe404, firecrawl, sergebulaev (LinkedIn, Facebook), producthunt-skills, gmapsscraper. Live Overpass tests: Kotli District (6 businesses), Islamabad (75 before stop), Azad Kashmir stalled (Overpass down), so added offline `import-osm`. Examples made international. 16 unit tests pass. First push to GitHub.
- 2026-11-29 (evening): Added the Piyam sheet export, `maps-sheet`, `messages`, `--search all`, towns from .pbf, installed-browser channel. Fixed: Excel file stayed locked after reading on Windows. 24 tests pass. Google Maps still not run live (Playwright package being installed on the home PC). Plan for the AJK run is in D:\Piyam\docs\AJK-Business-Scrape-Plan.md.
