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


def assign_week(members, points, last_task, weights=WEIGHTS,
                tasks=TASKS, double_priority=DOUBLE_PRIORITY):
    """Assign duty-group members to task slots -> {uid: task}.

    Fair (levels cumulative points by giving heavy slots to low-point members)
    and respects the hard no-repeat rule (nobody gets last week's task) whenever
    a valid assignment exists; only if none exists does it relax the rule.
    Deterministic: members sorted, first minimal-spread permutation wins.
    """
    members = sorted(members)
    slots = slots_for(len(members), tasks, double_priority)
    if len(members) == len(slots):
        return _assign_bijection(members, slots, points, last_task, weights)
    return _assign_degenerate(members, slots, points, last_task, weights)


def _spread(assignment, points, weights):
    new = {uid: points.get(uid, 0) + _task_weight(task, weights)
           for uid, task in assignment.items()}
    return max(new.values()) - min(new.values())


def _task_weight(task, weights):
    return sum(weights.get(t, 0) for t in str(task).split("+"))


def _violates_no_repeat(assignment, last_task):
    return any(last_task.get(uid) == task for uid, task in assignment.items())


def _best_assignment(members, slots, points, last_task, weights, enforce_no_repeat):
    best, best_spread = None, None
    for perm in permutations(members):
        assignment = dict(zip(perm, slots))
        if enforce_no_repeat and _violates_no_repeat(assignment, last_task):
            continue
        spread = _spread(assignment, points, weights)
        if best_spread is None or spread < best_spread:
            best, best_spread = assignment, spread
    return best


def _assign_bijection(members, slots, points, last_task, weights):
    best = _best_assignment(members, slots, points, last_task, weights, True)
    if best is None:  # no no-repeat-valid assignment exists -> relax it
        best = _best_assignment(members, slots, points, last_task, weights, False)
    return best


def _assign_degenerate(members, slots, points, last_task, weights):
    """Fewer members than slots (duty group < 3): every slot still covered;
    lowest-points members take the extras. Tasks combined with '+'."""
    ordered_slots = sorted(slots, key=lambda t: -weights.get(t, 0))
    queue = sorted(members, key=lambda u: (points.get(u, 0), u))
    buckets = {}
    for i, task in enumerate(ordered_slots):
        buckets.setdefault(queue[i % len(queue)], []).append(task)
    return {uid: "+".join(ts) for uid, ts in buckets.items()}


def rebalance(groups, points):
    """Move the lowest-points member from the larger group to the smaller until
    the two differ by at most one. Movers keep their points. Mutates + returns."""
    a, b = "A", "B"
    while abs(len(groups[a]) - len(groups[b])) >= 2:
        big, small = (a, b) if len(groups[a]) > len(groups[b]) else (b, a)
        mover = min(groups[big], key=lambda u: (points.get(u, 0), u))
        groups[big].remove(mover)
        groups[small].append(mover)
    return groups


def backfill_split(user_ids):
    """Split a roster into two balanced groups, deterministically by sorted uid
    (alternating A, B). Used once at rollout for existing members."""
    groups = {"A": [], "B": []}
    for i, uid in enumerate(sorted(str(u) for u in user_ids)):
        groups["A" if i % 2 == 0 else "B"].append(uid)
    return groups
