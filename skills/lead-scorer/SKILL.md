---
name: lead-scorer
description: Score every lead from 0 to 100 for what the user sells (website, ads, ai, social or general), with the reasons saved next to each score, so the best clients come first. Use when the user asks to rank, prioritise, qualify or find the best leads.
---

# Lead scorer

Ask the user what they sell, then pick the offer:

| Offer | Good lead looks like |
|---|---|
| `website` | No website, broken site, no https, not mobile friendly, site builder |
| `ads` | Has a website but no Meta pixel, no analytics, no Google Ads tag |
| `ai` | No chat or AI assistant, no online booking, busy (many reviews) |
| `social` | Missing Instagram, Facebook or TikTok |
| `general` | Only reachability and quality |

Every offer also adds points for:
- Reachability: a verified email, a phone number, WhatsApp
- Quality: review count, rating, being active on social media

Run `leadhunter score --offer <offer>`, then `leadhunter top --limit 20`. Filters:
- `--has-email`
- `--has-phone`
- `--no-website`
- `--city`
- `--category`
- `--min-score`

Explain the top leads to the user using their `score_reasons`. Do not invent reasons.
