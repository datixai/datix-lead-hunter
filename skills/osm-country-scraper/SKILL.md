---
name: osm-country-scraper
description: Collect every named business (shops, offices, clinics, restaurants, schools and more) in a country, state, district or city from OpenStreetMap, free and without API keys. Use for country-scale or state-scale business lists, "all businesses in <place>", or as the bulk first step of lead generation.
---

# OpenStreetMap business scraper

OpenStreetMap is open data (ODbL licence). You may store it and share it if you credit "(c) OpenStreetMap contributors". Coverage varies: big cities are well mapped, villages less so. Add Google Maps data for the towns that matter most.

## Fastest: offline import (recommended for states and countries)

```
leadhunter import-osm --extract <geofabrik-region> --area "<state or country>" --category <cats>
```

This downloads the country file once (it is reused for 7 days), reads it locally and keeps only the places inside the area's real border. It needs `pip install osmium`. Tell the user the download size before starting.

## Live servers (Overpass): good for cities and small regions

1. Check the area: `leadhunter area "<place>"`. The output shows the bounding box and how many 1 degree tiles it covers.
2. Pick categories: `leadhunter categories`. You can use:
   - a category such as `dentist`
   - a group such as `health`, `food`, `education`, `professional` or `retail`
   - `all`
   - a raw tag such as `shop=bakery`

   Separate several with commas.
3. Plan the job:
   ```
   leadhunter plan osm --area "<place>" --category <cats> --tile-deg <size>
   ```
   Tile size:
   - City: 0.25
   - State or province: 0.5
   - Country: 1.0

   Tiles that time out are split into four on their own.
4. Run it: `leadhunter work --job <id> --workers 6`. For huge countries, split the work across subagents as described in the `lead-hunter` skill.
5. Check results: `leadhunter status --job <id>`.

## Notes

- Results are matched across tiles and sources (by OSM id, then by name plus location, then by phone), so you can run it again without making duplicates.
- For repeated country jobs, run your own Overpass server and set `LEADHUNTER_OVERPASS=http://localhost:12345/api/interpreter`. This is kinder to the public servers and much faster.
