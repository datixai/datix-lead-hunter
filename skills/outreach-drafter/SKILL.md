---
name: outreach-drafter
description: Write personalised first-contact drafts (email, WhatsApp, LinkedIn or call script) for the top scored leads, using each lead's real score reasons, and save them to a file for the user to review and send. Never sends anything. Use when the user asks for cold emails, outreach messages or pitch drafts for their leads.
---

# Outreach drafter

## Steps

1. Ask the user for four things:
   - What they sell
   - Their sender name and company
   - The channel: email, WhatsApp or call
   - How many leads to cover
2. Export the leads:
   ```
   leadhunter export --out leads/outreach-input.csv --min-score 50 --limit 25
   ```
   Then read only the columns you need: name, category, city, website, score_reasons and email or phone.
3. Write one short draft per lead into `leads/outreach-drafts.md`, or a CSV with a `draft` column:
   - Under 120 words.
   - Open with one specific, true observation taken from `score_reasons`, for example "your site does not open well on phones".
   - One clear offer and one easy call to action.
   - Include an opt-out line ("Reply 'no' and I won't contact you again").
   - Never invent facts, fake familiarity or false urgency.
4. Give the user the file path and remind them:
   - They review and send each message themselves.
   - Follow local anti-spam law (for example CAN-SPAM in the US, GDPR and PECR in the EU and UK, CASL in Canada).
   - Honour opt-outs.

## Never

- Send emails or messages, or schedule sends.
- Post on social networks.
- Fill contact forms.
