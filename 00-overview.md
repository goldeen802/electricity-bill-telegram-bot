# Electric Bill Automation — Project Overview

## Goal

Automate splitting a shared electricity bill among room occupants:
read the bill (PDF) and the **typed kWh readings** from a WhatsApp
group, compute each person's share via an existing Excel macro, and
send the result back.

**Success for the whole project:** running `python run.py` produces a
correct per-room message file, with zero manual data entry.

---

## Design principle — files as interfaces

Each part is a separate script. Parts do **not** call each other in
memory. They communicate **only through files on disk**:

- A part's input = files written by the previous part.
- A part's output = files the next part reads.

Consequence: **any part runs alone** if you place its input files in the
right folder. You can test Part 4 without ever touching WhatsApp by
hand-writing a `bill.json` and `readings.json`.

---

## Data flow

```
config.json  ──────────────┐ (shared by all parts)
                            ▼
Part 1  WhatsApp Scraper  ──>  data/raw/<files>  +  data/raw/manifest.json
                            │
              ┌─────────────┴─────────────┐
              ▼                           ▼
Part 2  Bill Parser             Part 3  Reading Extractor
  ──> data/parsed/bill.json       ──> data/parsed/readings.json
              └─────────────┬─────────────┘
                            ▼
Part 4  Excel Writer + Macro  ──>  data/parsed/split.json
                            ▼
Part 5  Message Generator  ──>  data/output/messages.json  (+ optional send)
```

Parts 2 and 3 are independent of each other — both only need Part 1's
output. Part 4 needs both. Part 5 needs Part 4.

---

## Folder structure

```
electric-bill-automation/
├── config.json            # shared settings (see below)
├── .env                   # optional — only if bills are scanned PDFs
├── run.py                 # runs all 5 parts in order
├── whatsapp_scraper.py    # Part 1
├── bill_parser.py         # Part 2
├── reading_extractor.py   # Part 3
├── excel_writer.py        # Part 4
├── message_generator.py   # Part 5
├── requirements.txt
└── data/
    ├── raw/               # downloaded PDFs + manifest.json (incl. text messages)
    ├── parsed/            # bill.json, readings.json, split.json
    └── output/            # messages.json
```

---

## Shared config — `config.json`

The only file the next person should need to edit.

```json
{
  "whatsapp_group_name": "Apartment Electric Bill",
  "rooms": ["Big Room", "Middle Room", "Small Room"],
  "sender_to_room": {
    "Alice Tan": "Big Room",
    "Bob Lee":   "Middle Room",
    "Charlie":   "Small Room"
  },
  "room_keywords": {
    "Big Room":    ["big room", "big", "master"],
    "Middle Room": ["middle room", "middle", "mid"],
    "Small Room":  ["small room", "small"]
  },
  "paths": {
    "raw":    "data/raw",
    "parsed": "data/parsed",
    "output": "data/output"
  },
  "excel": {
    "workbook_path": "House Fund.xlsm",
    "input_cells": { "total_bill": "B2", "readings_start": "B5" },
    "macro_name": "CalculateSplit",
    "output_range": "D5:D10"
  }
}
```

- `sender_to_room` — WhatsApp display name → room (fallback signal).
- `room_keywords` — words a person might type to name a room directly
  (primary signal). Used by Part 3 to resolve which room a reading is
  for. See Part 3 for the resolution logic.

---

## Tech stack

| Part | Library | Needs internet? | Needs API key? |
|------|---------|-----------------|----------------|
| 1 WhatsApp scraper | playwright | yes (WhatsApp Web) | no |
| 2 Bill parser | pdfplumber | no | no |
| 3 Reading extractor | standard library only | no | no |
| 4 Excel writer | openpyxl + xlwings | no | no |
| 5 Message generator | playwright (send only) | yes (send only) | no |

---

## Cost & handoff

- With readings typed as text, **no part calls a paid API.** The
  project is effectively **free to run** and needs **no Anthropic API
  key and no Claude subscription.**
- The only thing that would reintroduce a cost is if the bill PDF is a
  scanned image (not text) — Part 2 then needs a vision fallback. Check
  your real bills; if they are normal text PDFs, ignore this.
- Handoff = give the next person the folder, they edit `config.json`,
  install Python deps, run `python run.py`. Excel on Windows is needed
  for Part 4.

---

## How to run

Full pipeline:

```bash
python run.py
```

Any single part (see each part's doc for required input files):

```bash
python bill_parser.py        # Part 2 alone
python reading_extractor.py  # Part 3 alone
```

---

## Build order (recommended)

Build and verify in this order — cheapest/most reliable first, most
fragile last:

1. Part 2 (Bill Parser) — pure local, test with a real PDF.
2. Part 3 (Reading Extractor) — pure local, test with hand-written text.
3. Part 4 (Excel Writer) — test with hand-written JSON inputs.
4. Part 5 (Message Generator) — test in dry-run mode.
5. Part 1 (WhatsApp Scraper) — most fragile; build last once the
   rest of the pipeline is proven.
