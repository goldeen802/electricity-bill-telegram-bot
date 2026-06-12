# Electricity Bill Bot (Telegram)

Splits the shared TNB electricity bill among rooms and sends each person their
share on Telegram. No WhatsApp, no manual sending, no Excel popups.

**Roommates only need the Telegram app on their phone** — nothing to install.
Only the one PC that hosts the bot needs Python.

## Monthly routine (all from your phone)

1. DM the bot `/newbill`.
2. Forward the TNB bill PDF to the bot.
3. Roommates submit their meter reading (see "Submitting readings").
   Check progress anytime with `/status`.
4. DM `/preview` to see everyone's amount.
5. DM `/send`. Each person gets their amount + the payment QR. Done.

The bot also writes the month into `House Fund.xlsm` so you can open it and
check the history anytime.

## Submitting readings

A reading is the room's current meter number (cumulative, e.g. `3448.1`).
The latest reading submitted for a room wins, so a typo is fixed by just
sending it again.

- Anyone can submit with a short room command: `/br 3448.1` (Big Room),
  `/sr1 1549.9` (Single Room), `/sr2 3314.9` (Small Room).
- A registered roommate can also submit their OWN room with `/reading 3448.1`.
- You (admin) key in a room the same way — just use `/br` / `/sr1` / `/sr2`.

Tip: tap the "/" menu in Telegram to see the available commands as a dropdown.

## Commands

Everyone:
- `/start` — register which room you live in (needed so the bot can DM you).
- `/br` `/sr1` `/sr2 <number>` — submit a room's meter reading.
- `/reading <number>` — submit your own registered room's reading.

Admin only (in a DM with the bot):
- `/newbill` — open a new billing cycle.
- *(forward the TNB PDF)* — the bot reads the total and kWh from it.
- `/status` — see who has submitted and the headcounts in use.
- `/headcount <Room> <number>` — set how many people split a room this cycle.
- `/people` — manage people and admins with tap buttons (see below).
- `/preview` — see everyone's amount before sending.
- `/send` — DM each person their amount + QR, write the ledger, close the cycle.

## Managing people and admins — `/people`

`/people` shows everyone who has registered, grouped by room (admins marked 👑),
with two tap buttons per person:

- **👑 Admin / ⬇️ Unadmin `<name>`** — promote or demote that person. To make
  yourself a normal user, tap your own ⬇️ Unadmin. (The bot won't let you remove
  the *last* admin, so nobody gets locked out.)
- **🗑 `<name>`** — remove that person's registration (e.g. they moved out).

This is the only place you manage admins — no config editing needed once the bot
has run the first time.

## Headcount (people per room)

`/preview` and `/status` show how many people each room is split between and
where that number came from:
- "registrations" — how many people tapped `/start` for that room (automatic).
- "admin override" — you set it this cycle with `/headcount Big Room 3`.
- "config default" — the fallback in `config.json` under `room_people`.

## Running it

The bot runs hidden in the background and starts itself every time you log in
(set up via `setup.bat`). You never start it by hand. It uses very little
memory (~50 MB) and negligible battery, and shows no window. If your PC is off
when someone submits, Telegram holds the message for ~24h and the bot catches
up when the PC is next on.

- To set it up the first time, or after moving the folder: run `setup.bat`.
- To stop it and remove auto-start: run `uninstall.bat`.

## Handing this over to the next person

The whole folder is the handover (copy it via USB/drive/zip — a git clone would
miss the private files: `config.json`, `.env`, `House Fund.xlsm`, the QR).

The easy way — keep the same bot, only change who's in charge:
1. Copy the folder to the new person's PC (this brings the ledger and its
   history, which the math needs).
2. Install Python 3.11+ from python.org (ticking "Add to PATH" is nice but not
   required — the launcher works without it).
3. Make them an admin: while you're still admin, have them `/start`, then open
   `/people` and tap **👑 Admin** next to their name. When ready, tap your own
   **⬇️ Unadmin** to step down.
4. Swap the payment QR if they collect the money: replace
   `assets/maybank_qr.jpeg` and adjust `house_fund_amount` / the message in
   `config.json` if needed.
5. Run `setup.bat` once on their PC so the bot auto-starts hidden.

If they want their OWN bot instead: create one with **@BotFather** (`/newbot`),
paste the token into `.env`, and everyone re-registers with `/start`.

`config.json` notes for a fresh setup: `admin_user_ids` is a list of admin
Telegram IDs (get yours from **@userinfobot**) — it seeds the first admin, after
which `/people` manages admins. `telegram.group_chat_id` is optional (set it so
`/newbill` announces in a group).

## Files

- `bot.py` — the bot (runs automatically; you never start it by hand).
- `calc.py` — the split math (bill / total kWh x each room's usage).
- `ledger.py` — writes the month into `House Fund.xlsm`.
- `store.py` — remembers who is in which room, the admins, and the current cycle.
- `bill_parser.py` — reads the TNB PDF.
- `message_generator.py` — builds each person's payment message.
- `start_bot.vbs` / `setup.bat` / `uninstall.bat` — hidden auto-start.
- `House Fund.xlsm` — your running ledger (kept private, not in git).
- `config.json` — your settings (kept private). `config.example.json` is the
  shareable template.
