# Electricity Bill Bot (Telegram)

Splits the shared TNB electricity bill among rooms and sends each person their
share on Telegram. No WhatsApp, no manual sending, no Excel popups.

## Monthly routine (all from your phone)

1. DM the bot `/newbill`.
2. Forward the TNB bill PDF to the bot.
3. Wait for roommates to submit their meter reading (see "Submitting readings").
   Check progress anytime with `/status`.
4. DM `/preview` to see everyone's amount.
5. DM `/send`. Each person gets their amount + the payment QR. Done.

The bot also writes the month into `House Fund.xlsm` so you can open it and
check the history anytime.

## Submitting readings

A reading is the room's current meter number (cumulative, e.g. `3448.1`).

- Anyone can submit with a short room command: `/br 3448.1` (Big Room),
  `/sr1 1549.9` (Single Room), `/sr2 3314.9` (Small Room).
- Or a registered roommate can submit their OWN room's reading with
  `/reading 3448.1`.
- You (admin) can key in ANY room yourself: `/setreading Big Room 3448.1`.

Tip: tap the "/" menu in Telegram to see the available commands as a dropdown.

## Commands

Everyone:
- `/start` — register which room you live in (needed so the bot can DM you).
- `/br` `/sr1` `/sr2 <number>` — submit a room's meter reading.
- `/reading <number>` — submit your own registered room's reading.

Admin only:
- `/newbill` — open a new billing cycle.
- `/setreading <Room> <number>` — set any room's reading.
- `/setpeople <Room> <count>` — change a room's headcount for this cycle.
- `/status` — see who has submitted and the headcounts in use.
- `/preview` — see everyone's amount before sending.
- `/send` — DM each person their amount + QR, write the ledger, close the cycle.

## Headcount (people per room)

`/preview` and `/status` show how many people each room is split between and
where that number came from:
- "registrations" — how many people tapped /start for that room (automatic).
- "admin override" — you set it this month with `/setpeople Big Room 3`.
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

1. Install Python 3.11+ from python.org (tick "Add python.exe to PATH").
2. In Telegram, message **@BotFather**, send `/newbot`, copy the token.
3. Copy `.env.example` to `.env` and paste the token after `TELEGRAM_BOT_TOKEN=`.
4. Message **@userinfobot** to get your numeric id; put it in `config.json` as
   `admin_user_id`.
5. (Optional) Create a Telegram group, add the bot, and set
   `telegram.group_chat_id` in `config.json` so /newbill announces there.
6. Double-click `setup.bat` once. The bot now runs hidden and starts itself at
   every login.

Everyone re-registers by DMing the bot `/start` and tapping their room.

## Files

- `bot.py` — the bot (runs automatically; you never start it by hand).
- `calc.py` — the split math (bill / total kWh x each room's usage).
- `ledger.py` — writes the month into `House Fund.xlsm`.
- `store.py` — remembers who is in which room and the current cycle.
- `bill_parser.py` — reads the TNB PDF.
- `message_generator.py` — builds each person's payment message.
- `start_bot.vbs` / `setup.bat` / `uninstall.bat` — hidden auto-start.
- `House Fund.xlsm` — your running ledger (kept private, not in git).
- `config.json` — your settings (kept private). `config.example.json` is the
  shareable template.
