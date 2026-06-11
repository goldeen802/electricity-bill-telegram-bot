# Part 1 — WhatsApp Scraper

## Purpose

Open WhatsApp Web with Playwright, find the bill group, and record
**every relevant message** — both downloaded files (the bill PDF) and
**text messages** (the typed kWh readings) — along with who sent each.

This part does **not** interpret the messages. It just captures them.
Room resolution and number extraction happen in Part 3.

This is the **most fragile** part — build it last.

---

## Inputs

| Input | Source | Notes |
|-------|--------|-------|
| `config.json` | shared | uses `whatsapp_group_name`, `paths.raw` |
| WhatsApp Web session | browser | first run shows a QR code to scan; session is then saved |
| `--since YYYY-MM-DD` | CLI flag (optional) | only scrape messages after this date; default: last 30 days |

No file inputs from other parts — this is the pipeline's entry point.

---

## Outputs

Written to `data/raw/`:

1. Any downloaded files (e.g. the bill `tnb_bill_apr.pdf`).
2. `manifest.json` — every captured message, files and text alike:

```json
{
  "generated_at": "2026-05-23T10:00:00",
  "group": "Apartment Electric Bill",
  "items": [
    {
      "type": "pdf",
      "file": "data/raw/tnb_bill_apr.pdf",
      "sender": "Alice Tan",
      "timestamp": "2026-05-20T18:30:00",
      "message_text": "April electric bill"
    },
    {
      "type": "text",
      "file": null,
      "sender": "Bob Lee",
      "timestamp": "2026-05-21T09:15:00",
      "message_text": "small room 312 kwh"
    },
    {
      "type": "text",
      "file": null,
      "sender": "Alice Tan",
      "timestamp": "2026-05-21T09:40:00",
      "message_text": "big room 540"
    }
  ]
}
```

- `type` is `"pdf"` (the bill), `"text"` (a typed reading), or
  `"image"` (kept for completeness, not expected in normal use now).
- `file` is `null` for text messages.
- The manifest records the **raw sender and text only** — no room
  field. Part 3 resolves rooms.

---

## How to run

```bash
python whatsapp_scraper.py                 # last 30 days
python whatsapp_scraper.py --since 2026-05-01
```

First run only: a browser window opens, scan the QR code. The session
is saved to `.wa_session/` so later runs skip the QR step.

---

## Run individually

This part has no upstream dependency — it always runs standalone.
It only needs `config.json` and a scanned WhatsApp session.

---

## Dependencies

```
playwright
```

Plus `playwright install chromium` once after install.

---

## Success criteria

- The bill PDF is downloaded into `data/raw/`.
- Every text message in the group (within the date window) appears in
  `manifest.json` with the correct sender and full message text.
- The scraper does not crash on stickers, voice notes, or other
  message types it doesn't care about — it simply skips them.

---

## Verification steps

1. Send 1 known PDF and 2–3 known text readings to a test group.
2. Run the scraper.
3. Confirm the PDF is in `data/raw/` and every text message appears in
   `manifest.json` with the right sender and exact text.

---

## Risks & open decisions

- **WhatsApp Web is unofficial.** Selectors can break on WhatsApp
  updates. Keep selector logic in one small, easy-to-patch function.
- **Re-auth.** Session can expire — handle "QR code visible again"
  gracefully and prompt the user instead of hanging.
- **Sender display names** matter, because Part 3 uses the sender as a
  fallback room signal. If two people share a display name, the
  fallback is unreliable — Part 3 will flag those for review.
  Decision: match on display name (simple, current plan) vs. phone
  number (stable, harder to read). Default: display name.
- **Ban risk** is low for personal, low-volume use. Add small delays;
  avoid rapid automated activity.
