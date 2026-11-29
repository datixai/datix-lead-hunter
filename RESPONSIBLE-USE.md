# Responsible use

Datix Lead Hunter collects **public business information** to help small agencies and freelancers find clients. It is built to be polite and lawful by default. Please keep it that way.

## What the tool does on purpose

- Sends one honest User-Agent (`datix-lead-hunter/<version>`) and keeps rate limits per host.
- Respects robots.txt when it visits business websites.
- Uses official APIs where they exist (Reddit, YouTube) and open data (OpenStreetMap).
- Stops when a site blocks it.
- Drafts outreach but never sends it.

## What the tool will not do

- Solve or bypass CAPTCHAs, logins, paywalls or rate limits.
- Rotate proxies or fake browser fingerprints to avoid blocks.
- Scrape logged-in areas of any site, private groups or private profiles.
- Send emails, DMs or posts automatically.

Pull requests that add any of these will not be merged.

## Your responsibilities

- **Google Maps:** automated access is against Google's Terms of Service. The module is off unless you pass `--accept-google-tos`, and the risk is yours.
- **OpenStreetMap:** data is ODbL. Credit "(c) OpenStreetMap contributors" when you share it. Do not overload the public Overpass servers. For repeated country-scale jobs, run your own.
- **Privacy law:** business contact data can still be personal data (for example, a sole trader's email). If you are in or target the EU or UK, GDPR and PECR apply. Have a lawful basis, keep only what you need, and delete on request.
- **Anti-spam law:** follow CAN-SPAM, GDPR and PECR, CASL and your local rules. Identify yourself, include an opt-out, and honour it.
- **Platform rules:** follow Reddit's Data API terms and the YouTube API Services terms.

The authors are not responsible for misuse.
