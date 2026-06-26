"""Pure chore-rotation logic — no Telegram, no I/O, fully unit-testable.

Responsibilities:
  slots_for(n)        — the task slots a duty group of n people must fill
  duty_group_for(...)  — which group is on duty for an ISO week
  iso_week_of(dt)      — '2026-W27' style key from a datetime
  assignment_due / reminder_due — time-window predicates for the heartbeat
  assign_week(...)     — fair, no-repeat assignment of members to slots
  rebalance(groups)    — keep two groups within one member of each other
  backfill_split(ids)  — split an existing roster into two balanced groups
"""
from itertools import permutations

TASKS = ("sweep", "mop", "wash")
DOUBLE_PRIORITY = ("sweep", "mop")
WEIGHTS = {"sweep": 2, "mop": 2, "wash": 1}


def slots_for(n, tasks=TASKS, double_priority=DOUBLE_PRIORITY):
    """Task slots for a duty group of n active members.

    n <= 3 -> all three base tasks (n<3 means someone doubles up; the caller's
    degenerate path handles fewer members than slots). n > 3 -> base three plus
    one extra per surplus member, added heaviest-first (double_priority), then
    cycling through any remaining tasks.
    """
    base = list(tasks)
    if n <= 3:
        return base
    extra_order = list(double_priority) + [t for t in tasks if t not in double_priority]
    slots = list(base)
    i = 0
    while len(slots) < n:
        slots.append(extra_order[i % len(extra_order)])
        i += 1
    return slots


def iso_week_of(dt):
    """'2026-W27' style key from a datetime (ISO year + zero-padded week)."""
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def duty_group_for(iso_week, order=("A", "B")):
    """Which group is on duty for an ISO week string; alternates by parity,
    order[0] on odd week numbers."""
    week_num = int(iso_week.split("-W")[1])
    return order[0] if week_num % 2 == 1 else order[1]


def assignment_due(now):
    """True once the current ISO week has reached Monday 08:00 — i.e. any time
    except Monday before 8am. Combined with the store's once-per-week guard this
    fires on time on Monday and acts as catch-up on later days."""
    return not (now.weekday() == 0 and now.hour < 8)


def reminder_due(now):
    """True from Sunday 09:00 onward (best-effort last-day nudge)."""
    return now.weekday() == 6 and now.hour >= 9
