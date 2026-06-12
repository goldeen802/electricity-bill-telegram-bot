# Electricity Bill Bot (Telegram)

Splits the shared TNB electricity bill among rooms and sends each person their
share on Telegram. No WhatsApp, no manual sending, no Excel popups.

**Roommates only need the Telegram app on their phone** — nothing to install.
Only the one PC that hosts the bot needs Python.

## Monthly routine (all from your phone)

1. DM the bot `/newbill`.
2. Forward the TNB bill PDF to the bot.
3. Roommates submit their meter reading in the group (see "Submitting readings").
   Check progress anytime with `/status`.
4. DM `/preview` to see everyone's amount.
5. DM `/send`. Each person gets their amount + the payment QR. Done.

The bot also writes the month into `House Fund.xlsm` so you can open it and
check the history anytime.

## Submitting readings

A reading is the room's current meter number (cumulative, e.g. `3448.1`).
The latest reading submitted for a room wins, so a typo is fixed by just
sending it again.

Two easy ways:
- **Tap** `/br`, `/sr1`, or `/sr2` from the "/" menu. The bot opens your
  keyboard asking for the number — type `3448.1` and send. That's it.
- **Or type it in one go:** `/sr1 3448.1`. A registered roommate can also use
  `/reading 3448.1` for their own room.

You (the admin) key in a room the same way — just use `/br` / `/sr1` / `/sr2`.

## Commands

Everyone:
- `/start` — register which room you live in (needed so the bot can DM you).
- `/br` `/sr1` `/sr2` — submit a room's reading (tap, then type the number).
- `/reading` — submit your own registered room's reading.

Admin only (in a DM with the bot):
- `/newbill` — open a new billing cycle (announces in the group if one is set).
- *(forward the TNB PDF)* — the bot reads the total and kWh from it.
- `/status` — see who has submitted and the headcounts in use.
- `/headcount <Room> <number>` — set how many people split a room this cycle
  (type it; it's intentionally not in the tap menu).
- `/people` — manage people and admins with tap buttons (see below).
- `/preview` — see everyone's amount before sending.
- `/send` — DM each person their amount + QR, write the ledger, close the cycle.
- `/chatid` — show the current chat's id (used once when setting up a group).

## Managing people and admins — `/people`

`/people` shows everyone who has registered, grouped by room (admins marked 👑),
with two tap buttons per person:

- **👑 Admin / ⬇️ Unadmin `<name>`** — promote or demote that person. To make
  yourself a normal user, tap your own ⬇️ Unadmin.
- **🗑 `<name>`** — remove that person completely (registration **and** admin).

The bot refuses to remove the **last** admin (whether by ⬇️ Unadmin or 🗑), so
nobody can get locked out. This is the only place you manage admins — no config
editing needed once the bot has run the first time.

## Headcount (people per room)

`/preview` and `/status` show how many people each room is split between and
where that number came from:
- "registrations" — how many people tapped `/start` for that room (automatic).
- "admin override" — you set it this cycle with `/headcount Big Room 3`.
- "config default" — the fallback in `config.json` under `room_people`.

## First-time setup with a Telegram group

1. **Create the bot:** in Telegram, message **@BotFather** → `/newbot` → choose a
   name and a username ending in `bot` → copy the token.
2. **Add the token:** copy `.env.example` to `.env` and paste the token after
   `TELEGRAM_BOT_TOKEN=`.
3. **Make yourself admin:** message **@userinfobot** to get your numeric id, and
   put it in `config.json` as `admin_user_ids` (a list, e.g. `[5641818296]`).
4. **Install Python 3.11+** from python.org on the host PC (ticking "Add to PATH"
   is nice but not required).
5. **Start the bot** once to test: run `python bot.py` (later, `setup.bat` makes
   it run hidden automatically — see "Running it").
6. **Create the Telegram group**, then **add your bot to it** (group → Add
   members → search your bot's username).
7. **Get the group id:** in the group, send `/chatid`. The bot replies with the
   id (a negative number). Put it in `config.json` as `telegram.group_chat_id`,
   then restart the bot. (Now `/newbill` will announce in the group.)
8. **Everyone registers once:** each roommate opens a **private chat** with the
   bot and sends `/start`, then taps their room. This is required — the bot can
   only DM someone their bill after they've started it once.

That's it. From then on, roommates submit readings in the group with
`/br` / `/sr1` / `/sr2`, and you run `/newbill` → forward PDF → `/preview` →
`/send`.

Notes:
- Keep the bot's privacy mode **on** (BotFather default). The bot still receives
  commands and replies to its own prompts, so readings work in the group, but it
  ignores all normal chatter.
- Do admin actions (`/preview`, `/send`, `/people`) in your **DM** with the bot
  for privacy; roommates use the **group** for readings.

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
2. Install Python 3.11+ on their PC.
3. Make them an admin: while you're still admin, have them `/start`, then open
   `/people` and tap **👑 Admin** next to their name. When ready, tap your own
   **⬇️ Unadmin** to step down.
4. Swap the payment QR if they collect the money: replace
   `assets/maybank_qr.jpeg` and adjust `house_fund_amount` / the message in
   `config.json` if needed.
5. Run `setup.bat` once on their PC so the bot auto-starts hidden.

If they want their OWN bot instead: create one with **@BotFather**, paste the
token into `.env`, and everyone re-registers with `/start`.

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
