# Part 5 — Message Generator

## Purpose

Turn the per-room split into a readable WhatsApp message, and
optionally send it back to the group.

Generation is a plain text template — **no AI, no cost.** Sending
reuses the Playwright session from Part 1.

---

## Inputs

| Input | Source |
|-------|--------|
| `config.json` | shared (`whatsapp_group_name`, `paths.output`) |
| `data/parsed/split.json` | Part 4 |
| `--send` | CLI flag (optional) — actually send; default is dry run |

---

## Outputs

Written to `data/output/messages.json`:

```json
{
  "generated_at": "2026-05-23T10:15:00",
  "billing_period": "2026-04",
  "messages": [
    {
      "room": "Room A",
      "text": "April electricity — Room A: RM145.20. Total bill RM412.50 split across 3 rooms. Please pay by 15 May."
    },
    {
      "room": "Room B",
      "text": "April electricity — Room B: RM133.10. ..."
    }
  ],
  "sent": false
}
```

The message wording is a configurable template. With `--send`, the
script posts to the group and sets `"sent": true`.

---

## How to run

```bash
python message_generator.py            # dry run — writes messages.json only
python message_generator.py --send     # also sends to the WhatsApp group
```

---

## Run individually

Hand-write a `split.json` in `data/parsed/` and run in dry-run mode.
No upstream parts needed. Sending additionally needs a scanned
WhatsApp session (from Part 1).

---

## Dependencies

```
playwright        # only needed for --send
```

Generation alone has no dependencies beyond the standard library.

---

## Success criteria

- `messages.json` contains one correct, readable message per room with
  the right amount.
- Dry run never sends anything.
- With `--send`, the message reaches the correct group.

---

## Verification steps

1. Run in **dry-run mode** first.
2. Review every message in `messages.json` for correct amounts and
   wording.
3. Only then run with `--send`, and confirm in WhatsApp.

---

## Risks & open decisions

- **Sending is irreversible.** Default is dry-run; `--send` is an
  explicit opt-in. Keep it that way.
- **One group message vs. per-room DMs.** Decision needed: post a
  single combined message to the group, or DM each room separately?
  Default plan — one combined message to the group.
- **WhatsApp Web fragility** applies to sending too (same caveats as
  Part 1). If selectors break, dry-run still works — only `--send`
  fails.
