# Electric Bill Automation — Project Overview

## Goal

Automate splitting a shared electricity bill among room occupants:
read the bill (forwarded as a PDF to a Telegram bot) and the **meter
readings** submitted via Telegram commands, compute each person's
share, write it to the Excel ledger, and DM each person their amount.

**Success for the whole project:** the Telegram bot collects readings,
parses the bill, computes the split, writes the ledger, and sends each
person their payment message — with zero manual data entry or Excel
popups.

---

## Design principle — files as interfaces

Each module is a separate script with a focused job. Modules communicate
through small, well-defined data structures (and the on-disk store /
ledger), not by reaching into each other's internals.

Consequence: **any module can be tested alone** with hand-written
inputs — e.g. you can test `calc.py` or `ledger.py` without ever
touching Telegram.

---

## Data flow

```
config.json  ──────────────┐ (shared by all modules)
                            ▼
Telegram bot (bot.py)
  - /newbill            -> store.py starts a new billing cycle
  - forwarded TNB PDF   -> bill_parser.py  -> bill total + per-room kWh
  - /reading, /br,
    /sr1, /sr2,
    /setreading         -> store.py records each room's meter reading
              │
              ▼
calc.py  ──>  each room's share of the bill (bill / total kWh x room's usage)
              │
              ▼
ledger.py (openpyxl)  ──>  writes the month's row into House Fund.xlsm
              │
              ▼
message_generator.py  ──>  per-person payment message + QR
              │
              ▼
Telegram Bot API  ──>  /send DMs each person their message
```

---

## Folder structure

```
Electricity-Bill-Splitter/
├── config.json            # private settings (not in git)
├── config.example.json    # shareable template
├── .env                    # TELEGRAM_BOT_TOKEN
├── bot.py                 # Telegram bot — commands, conversation flow
├── store.py                # current cycle state (readings, registrations)
├── bill_parser.py          # parses the forwarded TNB PDF
├── calc.py                  # split math
├── ledger.py                # writes the month's row into House Fund.xlsm
├── message_generator.py     # builds each person's payment message
├── start_bot.vbs / setup.bat / uninstall.bat   # hidden auto-start
├── House Fund.xlsm          # running ledger (private, not in git)
└── requirements.txt
```

---

## Shared config — `config.json`

The only file the next person should need to edit. See
`config.example.json` for the shareable template:

```json
{
  "rooms": ["Big Room", "Single Room", "Small Room"],
  "room_commands": { "br": "Big Room", "sr1": "Single Room", "sr2": "Small Room" },
  "admin_user_id": 0,
  "telegram": {
    "group_chat_id": 0,
    "reading_prompt": "Reply with your room's current meter reading (a number, e.g. 3448.1)."
  },
  "room_people": { "Big Room": 3, "Single Room": 1, "Small Room": 3 },
  "ledger": {
    "workbook_path": "House Fund.xlsm",
    "reading_sheet": "AC kWh reading"
  },
  "messaging": {
    "house_fund_amount": 50,
    "qr_image_path": "assets/maybank_qr.jpeg",
    "message_template": "..."
  }
}
```

- `room_commands` — maps the short per-room Telegram commands
  (`/br`, `/sr1`, `/sr2`) to room names.
- `room_people` — fallback headcount per room, used when nobody has
  registered or set an override for the current cycle.
- `admin_user_id` — the Telegram numeric id allowed to run admin
  commands (`/newbill`, `/setreading`, `/setpeople`, `/send`, etc).

---

## Tech stack

| Module | Library | Needs internet? | Needs API key? |
|--------|---------|-----------------|----------------|
| Telegram bot (bot.py) | python-telegram-bot | yes (Telegram Bot API) | no |
| Bill parser | pdfplumber | no | no |
| Split calc | standard library only | no | no |
| Ledger writer | openpyxl | no | no |
| Message generator | standard library only | no | no |

---

## Cost & handoff

- **No part calls a paid API.** The project is effectively **free to
  run** and needs **no Anthropic API key and no Claude subscription** —
  only a free Telegram bot token from @BotFather.
- The only thing that would reintroduce a cost is if the bill PDF is a
  scanned image (not text) — `bill_parser.py` then needs a vision
  fallback. Check your real bills; if they are normal text PDFs, ignore
  this.
- Handoff = give the next person the folder, they edit `config.json`,
  install Python deps, and run `setup.bat` once so the bot starts
  automatically. See `README.md` for the full handover checklist.

---

## How to run

The bot runs continuously in the background (set up via `setup.bat`,
see `README.md`). To run it manually for testing:

```bash
python bot.py
```

Individual modules can be tested alone with hand-written inputs, e.g.:

```bash
python bill_parser.py   # parse a sample PDF
python calc.py           # run the split math on sample numbers
```

---

## Build order (recommended)

Build and verify in this order — cheapest/most reliable first, most
fragile last:

1. `bill_parser.py` — pure local, test with a real TNB PDF.
2. `calc.py` — pure local, test with hand-written numbers.
3. `ledger.py` — test against a copy of `House Fund.xlsm` with openpyxl.
4. `message_generator.py` — test in dry-run mode (no Telegram send).
5. `bot.py` — wires the above together via Telegram commands; most
   integration-heavy, build last once the rest is proven.
