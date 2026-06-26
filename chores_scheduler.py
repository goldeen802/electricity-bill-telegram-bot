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
