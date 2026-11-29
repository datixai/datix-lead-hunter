---
name: youtube-channel-finder
description: Find YouTube channels for a topic and country through the official YouTube Data API, with subscriber, video and view counts, plus any business email and social links the channel lists in its public description. Use for influencer outreach, creator partnerships or finding businesses that publish video.
---

# YouTube channel finder

## Setup

Create an API key in Google Cloud with YouTube Data API v3 enabled, then set `YOUTUBE_API_KEY`.

Quota: each search page costs 100 units, and the daily limit is 10,000 units.

## Steps

1. Search:
   ```
   leadhunter youtube --query "real estate agent" --region GB --pages 2
   ```
2. Review: `leadhunter signals --source youtube`
3. Export: `leadhunter signals --source youtube --out leads/youtube.csv`

Only public channel data is used. Emails hidden behind YouTube's "view email" button are not collected.
