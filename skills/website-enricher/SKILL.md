---
name: website-enricher
description: Visit each lead's own website (home page plus contact and about pages) to collect public emails, phone numbers, social media links (Instagram, Facebook, LinkedIn, TikTok, YouTube, X, WhatsApp) and tech signals such as analytics, ad pixels, chat widgets, booking tools and site builder. Use after collecting businesses, or when the user asks for emails or socials of leads.
---

# Website enricher

Each site gets up to 4 pages: the home page plus up to 3 contact or about pages on the same site.

What it respects:
- robots.txt
- Public addresses only
- A 2 MB and 12 second limit per page
- One honest User-Agent

It also decodes Cloudflare-protected and "name [at] domain [dot] com" emails, because those are shown publicly on the page.

## Steps

1. Plan the job:
   ```
   leadhunter plan enrich
   ```
   Options:
   - `--min-score 40`: enrich only the better leads.
   - `--all`: redo sites already enriched.
2. Run it: `leadhunter work --job <id> --workers 12`. Websites are spread over many hosts, so more workers are fine. Each host still gets at most 1 request per second.
3. Follow with `email-verifier` and `lead-scorer`.

## Tech signals saved per lead

The fields are: google_analytics, google_tag_manager, meta_pixel, tiktok_pixel, google_ads, wordpress, shopify, wix, squarespace, woocommerce, chat_widget, booking_widget, https, mobile_viewport and site_error.

The scorer turns these into sales angles, for example "no Meta pixel" or "not mobile friendly".
