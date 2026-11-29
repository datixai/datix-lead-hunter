---
name: email-verifier
description: Check lead emails without sending anything - syntax, disposable domains, role addresses (info@, sales@), free mail and whether the domain accepts mail (MX lookup over DNS-over-HTTPS). Use before exporting or before any outreach to cut bounces.
---

# Email verifier

Run `leadhunter verify`. Add `--all` to re-check emails that already have a status.

Each email gets one status:

| Status | Meaning |
|---|---|
| `valid` | Personal or named address on a domain that receives mail |
| `valid_role` | Shared inbox such as info@ or sales@. It works, but replies come more slowly |
| `valid_free` | Gmail, Yahoo, Outlook and similar |
| `no_mx` | The domain cannot receive mail. Do not use it |
| `disposable` | Throwaway domain |
| `invalid` | Bad syntax |
| `unknown` | The DNS lookup failed. Try again later |

It does not connect to mail servers to probe mailboxes (SMTP RCPT checks), because that is unreliable and often treated as abuse.
