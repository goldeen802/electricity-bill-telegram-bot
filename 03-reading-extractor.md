# Part 3 — Reading Extractor

## Purpose

Read the typed kWh readings from the WhatsApp text messages captured by
Part 1, figure out **which of the 3 rooms** each reading belongs to,
and pull out the number.

This part was previously a photo reader using a vision API. Since
readings are now typed as text, it is **pure text parsing** — no AI, no
internet, no API key, no cost.

---

## Inputs

| Input | Source |
|-------|--------|
| `config.json` | shared (`rooms`, `sender_to_room`, `room_keywords`, `paths`) |
| `data/raw/manifest.json` | Part 1 — uses items where `type == "text"` |

---

## Outputs

Written to `data/parsed/readings.json`:

```json
{
  "generated_at": "2026-05-23T10:05:00",
  "readings": [
    {
      "room": "Big Room",
      "kwh": 540,
      "sender": "Alice Tan",
      "raw_message": "big room 540",
      "room_resolved_by": "keyword",
      "needs_review": false
    },
    {
      "room": "Small Room",
      "kwh": 312,
      "sender": "Bob Lee",
      "raw_message": "small room 312 kwh",
      "room_resolved_by": "keyword",
      "needs_review": false
    },
    {
      "room": null,
      "kwh": 210,
      "sender": "Unknown Number",
      "raw_message": "210",
      "room_resolved_by": null,
      "needs_review": true
    }
  ]
}
```

`room_resolved_by` is `"keyword"`, `"sender"`, or `null`, so you can
see how each room was decided.

---

## Room resolution logic

For each text message, determine the room using **two signals, checked
in priority order**:

1. **Keyword in the message text** (primary). If the message contains
   any keyword from `config.room_keywords` (e.g. "big room", "small",
   "master"), use that room. This is the strongest signal because the
   sender stated it explicitly. Match case-insensitively.

2. **Sender → room mapping** (fallback). If no keyword is found, map
   the WhatsApp sender to their room via `config.sender_to_room`.

If **neither** resolves a room, set `room: null` and
`needs_review: true`.

If a keyword and the sender mapping **disagree** (keyword says one
room, sender maps to another), trust the keyword but set
`needs_review: true` so a human can confirm.

This design supports the realistic case where one person types in
readings for several rooms — each message labels its own room.

---

## Number extraction

- Pull numeric values from the message with a regex (handles `"540"`,
  `"312 kwh"`, `"reading: 210.5"`).
- Exactly one number found → use it as `kwh`.
- Zero numbers found → `kwh: null`, `needs_review: true`.
- More than one number found → take none automatically;
  `needs_review: true` (ambiguous, e.g. "big room 540 small room 312"
  in one message).

---

## Edge cases → `needs_review: true`

- No number, or multiple numbers, in the message.
- Room cannot be resolved (unknown sender and no keyword).
- Keyword and sender mapping conflict.
- Two messages resolve to the **same room** — keep the latest by
  timestamp and flag both.
- A number that is implausible (e.g. negative, or far outside a sane
  kWh range defined in config) — optional sanity check.

The rule: never let an uncertain reading flow silently into the bill.

---

## How to run

```bash
python reading_extractor.py
```

---

## Run individually

Hand-write a `data/raw/manifest.json` containing a few `type: "text"`
items and run. No WhatsApp, no internet, no API key needed — this is
now one of the easiest parts to test in isolation.

---

## Dependencies

None beyond the Python standard library (`json`, `re`).

---

## Success criteria

- Every typed reading produces a `readings.json` entry with the
  correct room and number.
- Keyword-labelled messages resolve by keyword; unlabelled messages
  resolve by sender.
- Ambiguous, conflicting, or unresolvable messages are flagged
  `needs_review: true` rather than guessed.
- All 3 rooms end up with exactly one reading before Part 4 runs.

---

## Verification steps

1. Hand-write a manifest with a mix of cases: a keyword-labelled
   message, an unlabelled message from a known sender, a message with
   no number, and a message from an unknown sender.
2. Run the extractor.
3. Confirm each case resolves or flags as expected.

---

## Risks & open decisions

- **Free-text variety.** People type inconsistently ("BigRoom540",
  "540 for the big one", "big rm: 540"). Keep keyword lists in
  `config.room_keywords` generous, and rely on `needs_review` for the
  rest. Do not over-engineer the parser.
- **Missing readings.** If a room never sends a reading, Part 3 should
  report it as missing so Part 4 is not run with incomplete data.
- **Decision — strict vs. lenient parsing.** Default is lenient
  extraction plus aggressive review flagging. Revisit only if review
  flags become noisy in real use.
