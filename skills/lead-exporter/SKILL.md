---
name: lead-exporter
description: Export leads to CSV, Excel (.xlsx), JSON, or HubSpot and Pipedrive import files, with filters for score, email, phone, missing website, city and category. Use when the user wants the lead list as a file or in their CRM.
---

# Lead exporter

```
leadhunter export --out leads/ajk-clinics.xlsx --min-score 50 --has-phone
leadhunter export --out leads/hubspot.csv --format hubspot --has-email
leadhunter export --out leads/pipedrive.csv --format pipedrive
```

Filters:
- `--min-score`
- `--has-email`: valid or unchecked emails only
- `--has-phone`
- `--no-website`
- `--city`
- `--category`
- `--limit`

Notes:
- Cells starting with `=`, `+`, `-` or `@` are escaped, so scraped text cannot run spreadsheet formulas.
- Exports that include OpenStreetMap data must keep the credit "(c) OpenStreetMap contributors, ODbL". Excel exports add it on an About sheet, and JSON exports carry it in an `attribution` field.
- Tell the user the file path. Do not read the whole file into the conversation.
