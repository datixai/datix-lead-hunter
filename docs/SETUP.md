# Setup

## 1. Install

You need Python 3.10 or newer.

```
git clone https://github.com/datixai/datix-lead-hunter
cd datix-lead-hunter
```

Then link the skills into Claude Code and install the `leadhunter` command:

| System | Command |
|---|---|
| Windows | `powershell -File scripts\install-skills.ps1` |
| macOS or Linux | `sh scripts/install-skills.sh` |

You can also install it as a Claude Code plugin:

```
/plugin marketplace add datixai/datix-lead-hunter
/plugin install datix-lead-hunter@datix-lead-hunter
```

The plugin gives Claude the skills. You still need `pip install -e .` for the command itself.

## 2. Optional extras

| Feature | Install |
|---|---|
| Offline country import | `pip install osmium` |
| Google Maps | `pip install playwright` then `python -m playwright install chromium` |
| Excel export | `pip install openpyxl` |

## 3. API keys (only for the sources you use)

Put these in your shell environment, never in the repo.

| Source | Variables | Where to get them |
|---|---|---|
| Reddit | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | https://www.reddit.com/prefs/apps, "script" app |
| YouTube | `YOUTUBE_API_KEY` | Google Cloud console, enable YouTube Data API v3 |

OpenStreetMap, website enrichment and email checks need no keys.

## 4. Check

```
leadhunter doctor
```

## Database location

The default is `leadhunter-data/leads.db` in the folder you run from. Set `LEADHUNTER_DB` to use one shared file, for example on a network drive that several PCs or agents work from.

## Own Overpass server (for repeated country-scale jobs)

The public servers are shared by everyone. For big repeated jobs, run Overpass with Docker (image `wiktorn/overpass-api`) loaded with your country's extract from download.geofabrik.de, then point the tool at it:

```
LEADHUNTER_OVERPASS=http://localhost:12345/api/interpreter
```
