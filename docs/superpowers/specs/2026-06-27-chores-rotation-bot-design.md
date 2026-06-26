# Chores Rotation Bot — Design Spec

**Date:** 2026-06-27
**Status:** Draft (pending user review)
**Author:** brainstorming session

## Problem

The house wants a fair, low-friction way to rotate weekly cleaning chores
among **8 housemates**, with automatic reminders and a way to see who has
done what. Doing this by hand (a whiteboard, a group message, someone
nagging) is fragile: rotations drift, fairness is argued about, and the heavy
jobs always seem to land on the same people.

The same group already runs a **Telegram bill bot** (`bot.py`,
`python-telegram-bot` 21.6, JSON store, long-polling, inline-button + DM
registration). We want to reuse that machinery rather than build a second
independent system.

## Goal

A chores feature that:

- **Rotates fairly** — over time everyone does the heavy and light jobs an
  equal amount (tracked by cumulative effort points).
- **Never repeats** — nobody does the same job two duty-weeks in a row.
- **Runs itself** — assigns every Monday, reminds on Sunday, and self-heals
  when people join or leave.
- **Is effortless to join** — housemates are already registered/DM-unlocked
  from the bill bot, so joining chores is one tap in the group.

**Success:** every Monday 8am the on-duty group of 4 each get a DM with their
job and a ✅ Done button, a live `/chores` card shows progress, stragglers get
a Sunday-morning nudge, and the roster rebalances automatically when the
household changes — with no manual scheduling.

## Setup & rules (decided in brainstorming)

- **8 people → 2 fixed groups of 4** (Group A, Group B). Groups **alternate
  weeks** (week on / week off), keyed off ISO week number.
- **3 tasks:** `sweep` (floor), `mop` (floor), `wash` (sinks + stove + table,
  counts as one easier task).
- **Effort weights (per person, tunable):** `sweep 2`, `mop 2`, `wash 1`.
- **4 people, 3 tasks → sweeping is doubled** (two people split the house);
  everyone works every duty week (they rest the following week by rotation).
- **Timezone:** `Asia/Kuala_Lumpur` (UTC+8).
- **Schedule:** assign **Monday 08:00**, remind not-done **Sunday 09:00**.

### Why a points engine (not a fixed cycle)

With a doubled task, a naive fixed rotation falls into a 2-week **parity
trap** — the same two people always land the heavier weeks. A points engine
that picks, among the no-repeat-valid assignments, the one that best levels
cumulative points avoids this and keeps everyone within ~1 point. The engine
also gracefully absorbs irregular weeks (someone away, group sizes changing).

## Architecture

A new **chores module** runs **inside the same bot process and token** as the
bill bot — so the existing registry (already DM-unlocked) is reused and there
is one thing to run.

| File | Responsibility |
|---|---|
| `chores_scheduler.py` | Pure assignment logic: `slots_for(n)`, `assign_week(...)`, `rebalance(...)`. No Telegram imports → fully unit-testable, like `calc.py`. |
| `chores_store.py` | JSON persistence (`data/chores.json`): groups, points, last-task, current week, history, archived leavers. |
| `chores_bot.py` | Telegram handlers: join button, `/chores`, `/chores_points`, `/groups` admin manager, ✅ Done callback, the weekly JobQueue job + catch-up. |
| `bot.py` | Registers the chores handlers in `build_application()` alongside the bill handlers; starts the JobQueue. |

Handlers stay thin; all decision logic lives in the two pure/tested modules.

## Data model — `data/chores.json`

```jsonc
{
  "groups": { "A": [uid1, uid2, uid3, uid4], "B": [uid5, uid6, uid7, uid8] },
  "weights": { "sweep": 2, "mop": 2, "wash": 1 },
  "points":  { "uid1": 7, "uid2": 6, "...": 0 },      // cumulative effort
  "last_task": { "uid1": "sweep", "uid2": "wash" },     // for no-repeat filter
  "current_week": {
    "iso_week": "2026-W27",
    "duty_group": "A",
    "assignments": { "uid1": "sweep", "uid2": "sweep", "uid3": "mop", "uid4": "wash" },
    "done": { "uid1": true, "uid2": false, "uid3": false, "uid4": true }
  },
  "last_assigned_iso_week": "2026-W27",   // drives catch-up
  "history": [ { "iso_week": "...", "duty_group": "...", "assignments": {...}, "done": {...} } ],
  "archived": { "uid9": { "name": "...", "points": 12, "left_at": "..." } }
}
```

## Assignment engine — `chores_scheduler.py`

### `slots_for(n)` — task slots for a duty group of `n` active members

Doubling priority is heaviest-first (`sweep`, then `mop`):

| n | slots |
|---|---|
| 3 | `sweep, mop, wash` |
| 4 | `sweep, mop, wash, sweep` (normal case) |
| 5 | `sweep, mop, wash, sweep, mop` |
| n < 3 | present members cover all 3 tasks (lowest-points member takes the extra); admin warned |

### `assign_week(members, points, last_task, weights)`

1. Build `slots = slots_for(len(members))`.
2. Enumerate assignments of members → slots (≤ 24 perms for n=4 — brute force is fine).
3. **Filter out** any assignment where a member gets the *same task as their
   `last_task`* (hard variety rule; a filter, never a tiebreak).
4. Among survivors, choose the one that **minimizes the spread of resulting
   cumulative points** (heaviest slots → lowest-point members). Deterministic
   tie-break (by uid) so runs are reproducible.
5. Return `assignments`; caller updates `points`, `last_task`, `history`,
   `last_assigned_iso_week`.

Pure and deterministic → table-driven tests for fairness convergence,
no-repeat invariance, and parity-trap avoidance.

### `rebalance(groups, points)` — permanent group balancing

- While `|size(larger) − size(smaller)| ≥ 2`: **permanently move the
  lowest-points member** from the larger group to the smaller, until within 1.
- Moved members **keep their points** (still active, did that work).

### Membership transitions

- `on_join(uid, name)` → place in the **smaller** group (tie → A), set
  `points[uid] = min(points of that group's members)` (0 if empty), then
  `rebalance()`.
- `on_leave(uid)` → copy record to `archived`, remove from group + live maps,
  then `rebalance()`.
- `on_rejoin(uid)` → treated as a join: start at the joined group's **minimum
  points** (archived total kept only for audit, not restored as live points).

Scenarios this produces:
- 2 leave Group A (A=2, B=4) → rebalance moves B's lowest to A → **3/3**.
- A new person joins → dropped into the smaller group → back toward **4/4**.

## Weekly flow (PTB JobQueue)

A single weekly job (and an hourly heartbeat for catch-up) runs this sequence:

1. **Sync membership** — apply pending leavers/joiners (from the group's
   member-update handler, reusing the bill bot's existing leaver detection).
2. **`rebalance()`** defensively.
3. **Pick duty group** from ISO week parity.
4. **`slots_for(n)`** for the duty group's active count.
5. **`assign_week(...)`**; persist points / last_task / history.
6. **DM each assigned member**: e.g. "🧹 This week you're on **Mopping**. Tap
   ✅ when done." with an inline **✅ Done** button.
7. **Post a group summary** (gentle social visibility).

### Catch-up (laptop-off resilience)

The bot uses long-polling, so it only runs while the host is on. To avoid
silently skipping a week:

- `last_assigned_iso_week` records the last processed week.
- On **startup** and on an **hourly heartbeat**, if the current ISO week is
  past Monday 08:00 and `last_assigned_iso_week != current` → run the weekly
  sequence **immediately** (late, but never skipped). The Sunday reminder uses
  the same guard.
- Idempotent: a week is never assigned twice.

### Hosting

Build catch-up now (above) so the laptop deployment degrades gracefully. For
reliable Monday 08:00 delivery, **plan to move both bots to an always-on
host**. Because the bot uses long-polling it needs **no public URL** — only a
process that never sleeps. Good **free, always-on** options (verified mid-2026):

- **Recommended — Oracle Cloud Always Free, AMD x86 `VM.Standard.E2.1.Micro`**
  (1 GB RAM). Pick x86 over the ARM Ampere shape to avoid capacity errors and
  arch surprises. **Upgrade the account to Pay-As-You-Go** (card required, $0
  within Always Free limits) to remove Oracle's idle-reclamation policy that
  would otherwise reclaim an idle bot. Easily runs the single bot process.
- **Runner-up — Raspberry Pi Zero 2 W at home** (~$15–20 once, ~$1/yr power).
  No cloud-account churn, files stay local; depends on home power/internet.
- GCP e2-micro always-free works but is **US-only** regions. **Avoid**
  Render/Railway/PythonAnywhere/fly.io free (sleep on idle or no free tier) and
  new AWS accounts (6-month plan since Jul 2025, not perpetual).

Deployment: a single Linux **`systemd` service** (`Restart=always`,
`WantedBy=multi-user.target`) replaces the Windows Startup-folder launcher —
more robust (auto-restart + boot start + `journalctl` logs). Bills and chores
are one process (chores handlers registered alongside the bill handlers in
`build_application()`), so there is one token and one service. Set the VM
timezone to `Asia/Kuala_Lumpur` so the 08:00 job fires correctly. Code is
unchanged (already long-polling — no URL/ports); only watch path separators
(`pathlib`, not `C:\`) and re-create `.env` on the box. Catch-up stays as a
safety net. Migration is ~1–2 h and need not block initial delivery.

## Reminders

Sunday **09:00** job (with the same catch-up guard): DM every member of the
current duty group whose `done` is still false, with the ✅ Done button again.

## Registration — `/start` is the only entry

No separate chores registration. Chores enrollment piggybacks on the existing
`/start` flow (which already unlocks DMs and is required for bills):

- **Existing members:** a **one-time backfill** at rollout splits everyone
  already in the registry into balanced 4/4 groups (deterministic, by uid;
  points all 0). Zero action required of them.
- **New members:** when a user first completes the `/start` flow, they are
  **auto-enrolled** via `on_join(uid, name)` into the smaller group. No extra
  command or button.
- Admin **`/groups`** manager (mirrors the bill bot's `/people` inline UI) is
  the manual override: list both groups, move a person, or remove someone.

## Commands & menu organisation

Telegram's native "/" dropdown is a **flat list with no section headers**, so
grouping is done two ways:

- The flat menu is **registered in area order with an emoji prefix on every
  description** (🧾 bills, 🧽 chores, 🛠 admin), so related commands stay
  contiguous and read as grouped blocks. Scoped per-user via the bill bot's
  existing `set_my_commands` machinery (members see member commands; admins
  also see admin ones). Exact native-menu order:

  ```
  Member:
    /start    🧾 Register your room (+ enrolls you in chores)
    /reading  🧾 Submit your room's meter reading
    /br       🧾 Submit Big Room reading
    /sr1      🧾 Submit Small Room 1 reading
    /sr2      🧾 Submit Small Room 2 reading
    /chores   🧽 This week's chores & who's done
    /help     ℹ️ Show all commands by section

  Admin additionally (appended after the above):
    /newbill        🛠 Open a billing cycle
    /status         🛠 Who has submitted readings
    /preview        🛠 Preview everyone's amount
    /send           🛠 Send bill results
    /headcount      🛠 Set a room's headcount
    /people         🛠 Manage people & admins
    /groups         🛠 Manage chore groups
    /chores_points  🛠 Chore fairness audit
  ```
- A **`/help`** command posts a formatted message with **bold section titles**
  and related commands underneath — this is where the real grouping lives.

**Member `/help`:**

```
🧾 Electricity Bill
  /start    — register your room (one-time; also enrolls you in chores)
  /br /sr1 /sr2 — submit your room's meter reading
  /reading  — submit your own room's reading

🧽 Chores
  /chores   — this week's chores & who's done
  (your weekly job + ✅ Done button arrive by DM every Monday)
```

**Admin `/help`** additionally shows:

```
🛠 Admin — Bills
  /newbill /status /preview /send /headcount /people
🛠 Admin — Chores
  /groups        — view & manage chore groups
  /chores_points — fairness audit (cumulative points)
```

## Dashboard

- **`/chores`** — **public** (any housemate). Live status card:
  ```
  🧽 Chores — Week 2026-W27 — Group A on duty
    🧹 Sweep   — Ali ✅ , Sam ⬜
    🪣 Mop     — Jo ⬜
    🧼 Wash    — Mickey ✅
  Next week: Group B
  ```
  Pressing ✅ Done updates this card.
- **`/chores_points`** — **admin-only**. Cumulative points per person (fairness
  audit). Optionally also written to an Excel history sheet via `openpyxl`,
  consistent with the bill bot's ledger.

## Error handling & edge cases

- **Group not exactly 4** — `slots_for(n)` covers 3/4/5; `rebalance()` keeps
  groups within 1; `< 3` degrades (members double on tasks) + admin warned.
- **DM fails** (member never opened the bot) — caught per-user like
  `cmd_send`, reported to admin, never aborts the run.
- **Missed week / host off** — catch-up assigns on next boot/heartbeat; never
  double-assigns (guarded by `last_assigned_iso_week`).
- **Double-tap ✅ Done** — idempotent.
- **Leave then rejoin** — points restart at group minimum (not 0, not restored)
  to avoid both a free ride and weeks of punishing heavy jobs.
- **Moved member's no-repeat** — `last_task` travels with the person across a
  group move, so the variety rule still holds after rebalancing.

## Testing

- `tests/test_chores_scheduler.py` — fairness convergence over many simulated
  weeks (spread stays ≤ 1); no-repeat invariant never violated; parity-trap
  avoidance with doubled sweep; `slots_for` for n = 2..5; `rebalance` moves the
  correct member and keeps groups within 1.
- `tests/test_chores_store.py` — JSON round-trips; one-time backfill splits an
  existing registry into balanced groups; join/leave/rejoin points rules; week
  rollover; catch-up guard (no double assign).
- Handlers kept thin; logic verified in the pure modules.

## Config additions

`config.json` gains a `chores` block:

```jsonc
"chores": {
  "timezone": "Asia/Kuala_Lumpur",
  "assign_day": "mon", "assign_time": "08:00",
  "remind_day": "sun", "remind_time": "09:00",
  "tasks": ["sweep", "mop", "wash"],
  "weights": { "sweep": 2, "mop": 2, "wash": 1 },
  "double_priority": ["sweep", "mop"]
}
```

## Out of scope (YAGNI for v1)

- Reshuffling group membership for social variety (groups are fixed).
- A separate web dashboard (Telegram card + optional Excel is enough).
- Per-task photo proof / approval workflow.
