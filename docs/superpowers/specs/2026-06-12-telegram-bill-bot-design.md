# Telegram Bill Bot — Design Spec

**Date:** 2026-06-12
**Status:** Approved (ready for implementation plan)
**Author:** brainstorming session

## Problem

The current pipeline (`run.py`) uses WhatsApp Web browser automation
(Playwright) in two places:

1. **Input** — `whatsapp_scraper.py` scrapes the group for the TNB bill PDF
   and roommates' free-typed kWh readings, then `reading_extractor.py`
   regex-guesses which room each number belongs to.
2. **Output** — `whatsapp_sender.py` drives WhatsApp Web to send each room
   its payment message.

Both break whenever WhatsApp Web changes its UI. The reading-extraction step
is doubly fragile because it reverse-engineers free-form human text. The Excel
step (`excel_writer.py`) is a third fragile point: it drives Excel via COM and
needs a background thread to auto-click VBA popup dialogs.

## Goal

A workflow that is **robust** (survives messaging-app UI updates) and **zero
manual effort** for the admin (no hand-sending messages), while keeping the
trusted calculation logic and a human-readable Excel ledger.

**Success:** the admin starts a billing cycle, roommates submit readings with
one command, the admin forwards the bill PDF and taps `/send`, and every
roommate receives their private amount + QR — with no browser automation
anywhere.

## Solution overview

Replace the two WhatsApp browser-automation steps with a **Telegram bot** on
the official Bot API (long-polling — no hosting, no public URL, free, and
immune to UI redesigns). Reuse the proven middle of the pipeline.

```
                 ┌─────────────── Telegram Bot (bot.py) ───────────────┐
 Roommates ──▶  │  GROUP: /reading 3069 → sender→room map, confirm      │
 Admin ───────▶ │  DM: forward TNB PDF, /newbill /status /preview /send │
                └───────────────────────┬─────────────────────────────┘
                                         ▼   (files-as-interfaces, reused)
   bill_parser.py ──▶ readings store ──▶ calc.py (Python) ──▶ message_generator.py
                                         │                          │
                                         ├─▶ ledger.py → House Fund.xlsm (openpyxl)
                                         ▼                          ▼
                                    split.json              bot DMs each person:
                                                            amount + QR image
```

### Kept as-is
- `bill_parser.py` — PDF → bill.json (unchanged).
- `message_generator.py` — split → per-person message text (unchanged logic).
- `config.json` — same shape, minus `room_contacts` phone numbers (replaced
  by the Telegram registry) and minus WhatsApp-sender settings.

### New components
- `bot.py` — Telegram front end (commands, registration, group/DM handling,
  orchestration). Replaces `run.py` as the entry point.
- `calc.py` — Python port of the `AC_Calculator.CalculateACBill` VBA formula.
- `ledger.py` — appends the month's result row into `House Fund.xlsm` via
  `openpyxl` (edits the file on disk; no Excel app, no COM, no dialogs).
- `registry.json` — persistent identity store: `telegram_user_id →
  {name, room}`.
- `.env` — holds `TELEGRAM_BOT_TOKEN` (never committed).

### Retired
- `whatsapp_scraper.py`, `whatsapp_sender.py` — browser automation gone.
- `excel_writer.py` — COM automation + dialog-auto-click thread gone.
- `reading_extractor.py` regex room-guessing — replaced by identity mapping.

## Identity & data model

The "which room / which person" guessing disappears because **the sender's
Telegram identity is their room.**

- **Registration (one-time):** each roommate DMs the bot `/start` → bot shows
  inline room buttons (Big / Single / Small) → stores
  `telegram_user_id → {name, room}` in `registry.json`. This both maps
  readings to rooms and gives the bot permission/ability to DM that person
  their result later. Replaces the hardcoded `room_contacts` phone numbers.
- **Readings store (per cycle):** `{room → {kwh, submitted_by, at}}`.
  Latest submission for a room wins (matches current "last message wins").
- Persisted to disk so a bot restart loses nothing.

## Input style — decided

Readings are submitted with the command **`/reading <number>`** in the group,
**not** as bare numbers.

**Rationale:** Telegram bots run with **Privacy Mode ON by default**, meaning a
bot in a group only receives (a) command messages, (b) replies to its own
messages, and (c) @mentions — it never receives normal chatter. Therefore:

- `/reading 3069` → delivered to the bot, parsed, confirmed. Normal group
  texting is **provably never seen** by the bot, so it cannot be
  misinterpreted as a reading.
- A bare-number approach would require turning Privacy Mode OFF, making the bot
  receive every message and *guess* reading-vs-chat — reintroducing exactly the
  fragility we are removing. Rejected.

To remove the need to remember syntax, `/newbill` posts a pinned message with a
tappable **"Submit reading"** inline button that prompts the user for their
number.

## Flows

### Roommate (per month)
1. (Once, ever) DM the bot `/start`, pick their room.
2. In the group, `/reading 3069` (or tap the pinned "Submit reading" button).
3. Bot confirms in-group: `✅ Big Room: 3069 kWh recorded (Alice)`. Anyone in
   the room can re-submit to correct; latest wins.

### Admin (per month, in DM with the bot)
1. `/newbill` — opens a cycle; posts the pinned "Submit reading" prompt to the
   group.
2. Forward the **TNB bill PDF** to the bot → runs `bill_parser`, echoes period
   / total amount / total kWh.
3. `/status` — shows which rooms have/haven't submitted.
4. `/preview` — runs `calc.py`; shows the full split and the exact DM each
   person will receive (including QR) **before** anything sends.
5. `/send` — bot DMs each registered person their private amount + Maybank QR.

## Calculation port + Excel ledger

### Actual formula (verified against `House Fund.xlsm` row 91, 2026-06-12)

The live calculation is **NOT** the old tiered TNB tariff. The tiered columns
(`G:K`, params `R3:R6` / `S3:S7`) are vestigial and unused by the current rows
(88–91). The real formula on the `AC kWh reading` sheet is a **flat blended
rate**:

- Readings `B`/`C`/`D` are **cumulative meter readings** (BR / SR1 / SR2).
- `L` (rate) = `Q / F` = **bill amount ÷ total kWh**.
- `E` (total AC usage) = `SUM(B:D)this_row − SUM(B:D)prev_row`.
- `M`/`N`/`O` (room charge) = `(reading − prev_reading) × L`.
- per-person = room charge ÷ room headcount.
- `P` (electricity paid by House Fund) = `Q − (M+N+O)` (the common/non-AC part).
- `Q` = the TNB bill RM amount (an **input** from the PDF). `F` = total kWh
  (input from the PDF).

Worked example (row 91): `L = 520.05/1056 = 0.49247`;
BR usage `3448.1−3290.6 = 157.5` → charge `77.56` → `/3 = 25.85`.

### Implementation

- `calc.py` implements the flat-rate formula in pure Python. No Excel app, no
  COM, no popups. **It needs the previous cumulative readings** (to compute each
  room's usage = current − previous); these come from the last data row of the
  `AC kWh reading` sheet.
- Headcount resolution order: (1) per-cycle admin override (`/setpeople`),
  (2) count of people registered to the room, (3) `room_people` default in
  `config.json`. `/preview` and `/status` always print the headcount used and
  its source, so a non-technical successor can verify it at a glance.
- `ledger.py` appends the month's row into `House Fund.xlsm` with `openpyxl`
  (writes computed **values**, so the sheet shows correct numbers without
  needing Excel to recalc), and appends an `OUT` row to the `House Fund` sheet
  (`E`=date, `F`=`P` amount, `G`="TNB Bill (HF)"), mirroring the old macro.
- **Parity gate (hard requirement, first implementation task):** assert
  `calc.py` reproduces the known-good values already in the workbook for rows
  89/90/91 (e.g. bill `520.05`, kWh `1056` → BR `77.56`, per-person `25.85`,
  `P = 520.05 − (M+N+O)`). Pure-arithmetic fixtures — no Excel/COM needed.
  Divergence is a test failure, not a silent money bug.

## Robustness & error handling

- Official Bot API → no breakage on Telegram UI updates (core goal).
- `/preview` with a missing room reading → bot lists missing rooms and refuses
  `/send` until resolved (admin may explicitly force).
- `/send` to someone who never did `/start` → bot reports exactly who could not
  be reached, so the admin nudges only them.
- Secrets in `.env`; `registry.json` and readings persisted across restarts.
- Admin-only commands (`/newbill`, `/preview`, `/send`) gated to the admin's
  Telegram user id.

## Run model — phone-only operation

The admin operates **entirely from their phone** (Telegram app); the PC only
*hosts* the process. To avoid ever launching a bat by hand:

- `bot.py` is registered as a **Windows Task Scheduler** job that auto-starts at
  boot/login, run via **`pythonw.exe`** (no console window) and at **low
  process priority**.
- Long-polling — no server, no public URL, free.
- The PC need not be on 24/7: Telegram **queues bot updates for ~24h**, so a
  roommate's `/reading` sent while the PC is off is delivered when the PC is
  next on within that window.

### Resource & non-intrusiveness requirements (hard)
- **No GUI windows, ever.** No browser (Playwright removed) and no Excel app
  (COM removed; `openpyxl` edits the workbook on disk). Nothing may surface on
  screen during a meeting.
- Idle footprint must stay tiny (long-poll wait; ~30–60 MB RAM, ~0% idle CPU).
- Run windowless (`pythonw.exe`) and below-normal priority so it never competes
  with foreground apps.

## Handoff / packaging

Ships as a self-contained folder (matching the existing `setup.bat` style):

- `setup.bat` — installs deps **and** registers the hidden auto-start Task
  Scheduler job in one run.
- `uninstall.bat` — removes the scheduled task cleanly.
- `.env.example` — `TELEGRAM_BOT_TOKEN` placeholder.
- `config.json` — rooms, admin id, ledger cell map.
- README **Handoff** section: next person creates their own bot via BotFather,
  pastes the token into `.env`, sets `admin_user_id` and room names, runs
  `setup.bat` once; roommates re-register with `/start`.
- No PyInstaller `.exe` (keep the money-touching calc/ledger code inspectable).

## Out of scope (YAGNI)

- Hosting / always-on deployment (polling on the PC is enough).
- Multi-household / multi-group support.
- Web dashboard. The Excel ledger is the record-of-truth UI.
- Automated payment reconciliation (roommates still screenshot receipts).

## Open items for the plan

- Formula already extracted and documented above (flat rate; no tiers).
- `House Fund.xlsm` layout confirmed: `AC kWh reading` data appended after the
  last row (currently row 91); cumulative readings in `B`/`C`/`D`, total kWh in
  `F`, bill amount in `Q`, computed charges in `M`/`N`/`O`, HF part in `P`.
  `House Fund` sheet OUT block: `E`=date, `F`=amount, `G`=remark, from row 5.
- `config.json` migration: drop `room_contacts`; add `admin_user_id`,
  `telegram` block (token via `.env`), and `room_people` defaults; keep
  `messaging` and `rooms`; replace the `excel` macro/COM block with a ledger
  cell-map (sheet names + column letters).
- Readings are cumulative and **carry forward**: each cycle's submitted
  readings become next cycle's "previous" via the appended ledger row.
