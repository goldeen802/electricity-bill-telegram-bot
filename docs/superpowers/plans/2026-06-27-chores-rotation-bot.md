# Chores Rotation Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a fair, self-running weekly chore rotation to the existing Telegram bill bot — same process, same token — that assigns sweep/mop/wash to an on-duty group of 4 every Monday, reminds stragglers on Sunday, and rebalances automatically when people join or leave.

**Architecture:** Three new files. `chores_scheduler.py` holds *pure* rotation maths (no Telegram, no I/O) — the points-and-no-repeat assignment engine, group rebalancing, and ISO-week helpers. `chores_store.py` is JSON persistence over `data/chores.json` (groups, points, last-task, current week, catch-up marker, history, archived leavers). `chores_bot.py` holds thin Telegram handlers + the hourly heartbeat job that drives assignment/reminders (heartbeat-driven so a laptop-off week is never silently skipped). `bot.py`'s `build_application()` wires them in.

**Tech Stack:** Python 3, `python-telegram-bot[job-queue]==21.6` (JobQueue/APScheduler), stdlib `json`/`zoneinfo`/`itertools`, pytest. Mirrors the bill bot's existing `calc.py` (pure, tested) + `store.py` (JSON) + `bot.py` (thin handlers) split.

---

## File structure

| File | Responsibility | Tested? |
|---|---|---|
| `chores_scheduler.py` | Pure: `slots_for`, `duty_group_for`, `iso_week_of`, `assignment_due`, `reminder_due`, `assign_week`, `rebalance`, `backfill_split`. | Yes — `tests/test_chores_scheduler.py` |
| `chores_store.py` | `ChoresStore`: load/save `data/chores.json`, `backfill`, `on_join`/`on_leave`, `record_assignment`, `mark_done`, catch-up markers. | Yes — `tests/test_chores_store.py` |
| `chores_bot.py` | Pure render helpers (`render_chores_card`, `render_points`, help text) + thin handlers + heartbeat job. | Render helpers tested — `tests/test_chores_render.py`; handlers verified manually |
| `bot.py` | Register chores handlers/commands, init `ChoresStore`, start JobQueue, hook `/start` → `on_join` and leave → `on_leave`. | Manual smoke |
| `config.example.json`, `requirements.txt`, `DEPLOY.md` | Config block, job-queue extra, single-service deploy note. | n/a |

**Conventions to follow (from the existing bill bot):**
- UIDs are stored as **strings** in JSON (the bill `store.py` uses `str(user_id)` keys). Do the same everywhere in chores.
- Tests are plain functions taking `tmp_path`; import modules directly (`from chores_scheduler import ...`) — `conftest.py` already puts the repo root on `sys.path`.
- JSON written with `json.dump(data, f, indent=2, ensure_ascii=False)`.

---

## Task 1: Dependencies & config scaffolding

**Files:**
- Modify: `requirements.txt`
- Modify: `config.example.json`

- [ ] **Step 1: Add the JobQueue extra to requirements**

Edit `requirements.txt` — change the telegram line to pull the job-queue extra (APScheduler):

```
pdfplumber==0.10.3
openpyxl==3.1.5
python-telegram-bot[job-queue]==21.6
python-dotenv==1.0.1
```

- [ ] **Step 2: Install it**

Run: `pip install -r requirements.txt`
Expected: installs `APScheduler` and `pytz` alongside telegram; no errors.

- [ ] **Step 3: Add the `chores` config block**

In `config.example.json`, add a top-level `"chores"` key (sibling of the existing keys). Use exactly:

```jsonc
"chores": {
  "timezone": "Asia/Kuala_Lumpur",
  "tasks": ["sweep", "mop", "wash"],
  "weights": { "sweep": 2, "mop": 2, "wash": 1 },
  "double_priority": ["sweep", "mop"],
  "data_path": "data/chores.json"
}
```

Note: the code defaults these if the block is missing, so an un-updated local `config.json` still runs — but document the block here.

- [ ] **Step 4: Commit**

```bash
git add requirements.txt config.example.json
git commit -m "chore: add job-queue extra and chores config block"
```

---

## Task 2: `slots_for` — task slots per duty-group size

**Files:**
- Create: `chores_scheduler.py`
- Test: `tests/test_chores_scheduler.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_chores_scheduler.py`:

```python
from chores_scheduler import slots_for


def test_slots_for_three_is_one_each():
    assert slots_for(3) == ["sweep", "mop", "wash"]


def test_slots_for_four_doubles_sweep():
    assert slots_for(4) == ["sweep", "mop", "wash", "sweep"]


def test_slots_for_five_doubles_sweep_then_mop():
    assert slots_for(5) == ["sweep", "mop", "wash", "sweep", "mop"]


def test_slots_for_under_three_still_covers_all_tasks():
    # fewer people than tasks: all three still listed (a member will double up)
    assert slots_for(2) == ["sweep", "mop", "wash"]
    assert slots_for(1) == ["sweep", "mop", "wash"]
```

- [ ] **Step 2: Run it to verify failure**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'chores_scheduler'`.

- [ ] **Step 3: Create `chores_scheduler.py` with `slots_for`**

```python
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
```

- [ ] **Step 4: Run it to verify pass**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add chores_scheduler.py tests/test_chores_scheduler.py
git commit -m "feat: slots_for — task slots per duty-group size"
```

---

## Task 3: ISO-week helpers & time-window predicates

**Files:**
- Modify: `chores_scheduler.py`
- Test: `tests/test_chores_scheduler.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chores_scheduler.py`:

```python
from datetime import datetime
from chores_scheduler import (
    iso_week_of, duty_group_for, assignment_due, reminder_due,
)


def test_iso_week_of_formats_year_and_zero_padded_week():
    assert iso_week_of(datetime(2026, 6, 29)) == "2026-W27"  # a Monday


def test_duty_group_alternates_by_week_parity():
    assert duty_group_for("2026-W27") == "A"   # odd week -> A
    assert duty_group_for("2026-W28") == "B"   # even week -> B


def test_assignment_due_everywhere_except_monday_before_8():
    assert assignment_due(datetime(2026, 6, 29, 7, 0)) is False  # Mon 07:00
    assert assignment_due(datetime(2026, 6, 29, 8, 0)) is True   # Mon 08:00
    assert assignment_due(datetime(2026, 6, 30, 3, 0)) is True   # Tue (catch-up)


def test_reminder_due_only_sunday_from_9am():
    assert reminder_due(datetime(2026, 7, 5, 9, 0)) is True    # Sunday 09:00
    assert reminder_due(datetime(2026, 7, 5, 8, 0)) is False   # Sunday 08:00
    assert reminder_due(datetime(2026, 7, 4, 9, 0)) is False   # Saturday
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: FAIL — `ImportError: cannot import name 'iso_week_of'`.

- [ ] **Step 3: Implement the helpers**

Append to `chores_scheduler.py`:

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add chores_scheduler.py tests/test_chores_scheduler.py
git commit -m "feat: ISO-week key, duty-group parity, assign/remind time windows"
```

---

## Task 4: `assign_week` — the points + no-repeat engine (main case)

**Files:**
- Modify: `chores_scheduler.py`
- Test: `tests/test_chores_scheduler.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chores_scheduler.py`:

```python
from chores_scheduler import assign_week, WEIGHTS


def _simulate(members, weeks):
    """Run assign_week for N consecutive weeks, carrying points + last_task.
    Returns (points, history) where history is a list of {uid: task} dicts."""
    points = {m: 0 for m in members}
    last_task = {}
    history = []
    for _ in range(weeks):
        a = assign_week(members, points, last_task, WEIGHTS)
        for uid, task in a.items():
            for t in task.split("+"):
                points[uid] += WEIGHTS[t]
            last_task[uid] = task
        history.append(a)
    return points, history


def test_assign_week_covers_every_slot_for_four():
    a = assign_week(["1", "2", "3", "4"], {m: 0 for m in "1234"}, {}, WEIGHTS)
    assert sorted(a.values()) == ["mop", "sweep", "sweep", "wash"]


def test_no_one_repeats_their_previous_task():
    members = ["1", "2", "3", "4"]
    _, history = _simulate(members, 12)
    for prev, cur in zip(history, history[1:]):
        for uid in members:
            assert cur[uid] != prev[uid], f"{uid} repeated {cur[uid]}"


def test_fairness_points_stay_within_one_point():
    # The parity-trap check: with doubled sweep a naive cycle would drift;
    # the points engine must keep everyone within ~1 point over many weeks.
    members = ["1", "2", "3", "4"]
    points, _ = _simulate(members, 40)
    assert max(points.values()) - min(points.values()) <= 1


def test_lowest_points_member_gets_a_heavy_task():
    # Member "3" is behind; the engine should hand them a 2-point task.
    points = {"1": 5, "2": 5, "3": 0, "4": 5}
    last_task = {"1": "wash", "2": "wash", "3": "wash", "4": "wash"}
    a = assign_week(["1", "2", "3", "4"], points, last_task, WEIGHTS)
    assert a["3"] in ("sweep", "mop")
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: FAIL — `ImportError: cannot import name 'assign_week'`.

- [ ] **Step 3: Implement `assign_week` + helpers (bijection path)**

Append to `chores_scheduler.py`:

```python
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
```

- [ ] **Step 4: Add the degenerate stub so imports resolve**

Also append (the full degenerate test comes in Task 5; this makes Task 4 importable):

```python
def _assign_degenerate(members, slots, points, last_task, weights):
    """Fewer members than slots (duty group < 3): every slot still covered;
    lowest-points members take the extras. Tasks combined with '+'."""
    ordered_slots = sorted(slots, key=lambda t: -weights.get(t, 0))
    queue = sorted(members, key=lambda u: (points.get(u, 0), u))
    buckets = {}
    for i, task in enumerate(ordered_slots):
        buckets.setdefault(queue[i % len(queue)], []).append(task)
    return {uid: "+".join(ts) for uid, ts in buckets.items()}
```

- [ ] **Step 5: Run to verify pass**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: all passed (12 tests).

- [ ] **Step 6: Commit**

```bash
git add chores_scheduler.py tests/test_chores_scheduler.py
git commit -m "feat: assign_week points+no-repeat engine (fairness within 1 point)"
```

---

## Task 5: `assign_week` degenerate path (duty group < 3)

**Files:**
- Test: `tests/test_chores_scheduler.py` (implementation already added in Task 4)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_chores_scheduler.py`:

```python
def test_degenerate_two_members_cover_all_three_tasks():
    a = assign_week(["1", "2"], {"1": 0, "2": 0}, {}, WEIGHTS)
    covered = set()
    for task in a.values():
        covered.update(task.split("+"))
    assert covered == {"sweep", "mop", "wash"}


def test_degenerate_lowest_points_member_takes_the_extra():
    # "2" has fewer points -> should carry two tasks (the doubled load).
    a = assign_week(["1", "2"], {"1": 10, "2": 0}, {}, WEIGHTS)
    assert "+" in a["2"]
    assert "+" not in a["1"]
```

- [ ] **Step 2: Run to verify pass**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: both new tests PASS (implementation landed in Task 4).
(If they fail, fix `_assign_degenerate` — do not edit the tests.)

- [ ] **Step 3: Commit**

```bash
git add tests/test_chores_scheduler.py
git commit -m "test: degenerate duty-group<3 covers all tasks, lowest-points doubles"
```

---

## Task 6: `rebalance` & `backfill_split`

**Files:**
- Modify: `chores_scheduler.py`
- Test: `tests/test_chores_scheduler.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chores_scheduler.py`:

```python
from chores_scheduler import rebalance, backfill_split


def test_rebalance_moves_lowest_points_from_larger_group():
    groups = {"A": ["1", "2"], "B": ["3", "4", "5", "6"]}
    points = {"3": 9, "4": 2, "5": 9, "6": 9}  # "4" is lowest in B
    rebalance(groups, points)
    assert "4" in groups["A"]
    assert abs(len(groups["A"]) - len(groups["B"])) <= 1


def test_rebalance_noop_when_within_one():
    groups = {"A": ["1", "2", "3"], "B": ["4", "5"]}
    before = {g: list(m) for g, m in groups.items()}
    rebalance(groups, {})
    assert groups == before


def test_backfill_split_balances_eight_into_four_four():
    groups = backfill_split(["8", "7", "6", "5", "4", "3", "2", "1"])
    assert len(groups["A"]) == 4 and len(groups["B"]) == 4
    # deterministic by sorted uid, alternating
    assert groups["A"] == ["1", "3", "5", "7"]
    assert groups["B"] == ["2", "4", "6", "8"]
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: FAIL — `ImportError: cannot import name 'rebalance'`.

- [ ] **Step 3: Implement both**

Append to `chores_scheduler.py`:

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_scheduler.py -v`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add chores_scheduler.py tests/test_chores_scheduler.py
git commit -m "feat: rebalance (within-one) and deterministic backfill_split"
```

---

## Task 7: `ChoresStore` — persistence skeleton & round-trip

**Files:**
- Create: `chores_store.py`
- Test: `tests/test_chores_store.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_chores_store.py`:

```python
from chores_store import ChoresStore


def make_store(tmp_path):
    return ChoresStore(path=tmp_path / "chores.json")


def test_backfill_splits_existing_roster_and_persists(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4", "5", "6", "7", "8"])
    groups = s.all_members()
    assert len(groups["A"]) == 4 and len(groups["B"]) == 4
    # reload from disk -> same groups
    s2 = make_store(tmp_path)
    assert s2.all_members() == groups


def test_group_of_finds_member(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2"])
    assert s.group_of("1") in ("A", "B")
    assert s.group_of("999") is None
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'chores_store'`.

- [ ] **Step 3: Create `chores_store.py`**

```python
"""JSON-backed persistence for the chores rotation feature (data/chores.json).

Holds: groups (A/B -> [uid]), cumulative points, each person's last task (for
the no-repeat rule), display names, the current week's assignment + done flags,
the catch-up markers, history, and archived leavers. UIDs are stored as strings
(matching the bill bot's store.py). All rotation maths lives in
chores_scheduler; this module is state + I/O only.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from chores_scheduler import rebalance, backfill_split, WEIGHTS


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _load(path, default):
    p = Path(path)
    if not p.exists():
        return json.loads(json.dumps(default))  # deep copy of default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


_DEFAULT = {
    "groups": {"A": [], "B": []},
    "points": {},
    "last_task": {},
    "names": {},
    "current_week": None,
    "last_assigned_iso_week": None,
    "last_reminded_iso_week": None,
    "history": [],
    "archived": {},
}


class ChoresStore:
    def __init__(self, path, weights=None):
        self.path = path
        self._data = _load(path, _DEFAULT)
        for key, val in _DEFAULT.items():
            self._data.setdefault(key, json.loads(json.dumps(val)))
        self.weights = weights or dict(WEIGHTS)

    def _persist(self):
        _save(self.path, self._data)

    # ---- membership reads ----
    def all_members(self):
        return {g: list(m) for g, m in self._data["groups"].items()}

    def group_of(self, uid):
        uid = str(uid)
        for g, members in self._data["groups"].items():
            if uid in members:
                return g
        return None

    # ---- one-time backfill ----
    def backfill(self, user_ids):
        """Split an existing roster into balanced groups (points seeded to 0)."""
        ids = [str(u) for u in user_ids]
        self._data["groups"] = backfill_split(ids)
        for uid in ids:
            self._data["points"].setdefault(uid, 0)
        self._persist()
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_store.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add chores_store.py tests/test_chores_store.py
git commit -m "feat: ChoresStore skeleton — load/save + backfill"
```

---

## Task 8: `ChoresStore` — join / leave / rejoin points rules

**Files:**
- Modify: `chores_store.py`
- Test: `tests/test_chores_store.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chores_store.py`:

```python
def test_on_join_places_in_smaller_group_at_group_min_points(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4", "5", "6"])   # 3 / 3
    # give group A higher points so min is meaningful
    s._data["points"] = {"1": 4, "3": 6, "5": 8, "2": 2, "4": 2, "6": 2}
    s._persist()
    g = s.on_join("9", "Newbie")
    # joins the (still 3-member) smaller side, lands at that group's min points
    members = s.all_members()[g]
    assert "9" in members
    assert s._data["points"]["9"] == min(s._data["points"][u] for u in members if u != "9")


def test_on_leave_archives_and_rebalances(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4", "5", "6", "7", "8"])  # 4 / 4
    g = s.group_of("1")
    other = "B" if g == "A" else "A"
    # drop two from g -> 2 vs 4 -> rebalance pulls one over -> 3 / 3
    s.on_leave("1")
    second = s.all_members()[g][0]
    s.on_leave(second)
    sizes = sorted(len(m) for m in s.all_members().values())
    assert sizes == [3, 3]
    assert "1" in s._data["archived"]
    assert "1" not in s._data["points"]


def test_rejoin_resets_to_group_min_not_archived_total(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4"])      # A:[1,3]  B:[2,4]
    s.on_leave("1")                        # "1" archived; A:[3]
    s._data["points"]["3"] = 5             # the group moved on while "1" was gone
    s._data["points"]["2"] = 9
    s._data["points"]["4"] = 9
    s._persist()
    g = s.on_join("1", "Returner")        # rejoin == join at the joined group's min
    others = [u for u in s.all_members()[g] if u != "1"]
    assert s._data["points"]["1"] == min(s._data["points"][u] for u in others)
    assert "1" not in s._data["archived"]
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_store.py -v`
Expected: FAIL — `AttributeError: 'ChoresStore' object has no attribute 'on_join'`.

- [ ] **Step 3: Implement the transitions**

Append to the `ChoresStore` class in `chores_store.py`:

```python
    def _group_min_points(self, group):
        members = self._data["groups"][group]
        if not members:
            return 0
        return min(self._data["points"].get(u, 0) for u in members)

    def on_join(self, uid, name):
        """Add a new/returning member to the smaller group at that group's min
        points, clear any stale last_task/archive, then rebalance. Returns the
        group they ended up in. No-op (returns current group) if already in."""
        uid = str(uid)
        existing = self.group_of(uid)
        if existing:
            self._data["names"][uid] = name
            self._persist()
            return existing
        groups = self._data["groups"]
        smaller = "A" if len(groups["A"]) <= len(groups["B"]) else "B"
        new_points = self._group_min_points(smaller)  # compute BEFORE adding uid
        groups[smaller].append(uid)
        self._data["points"][uid] = new_points
        self._data["names"][uid] = name
        self._data["last_task"].pop(uid, None)
        self._data["archived"].pop(uid, None)
        rebalance(groups, self._data["points"])
        self._persist()
        return self.group_of(uid)

    def on_leave(self, uid):
        """Archive a member's record, remove them, then rebalance. Returns True
        if they were enrolled."""
        uid = str(uid)
        g = self.group_of(uid)
        if g is None:
            return False
        self._data["groups"][g].remove(uid)
        self._data["archived"][uid] = {
            "name": self._data["names"].get(uid),
            "points": self._data["points"].pop(uid, 0),
            "left_at": _now(),
        }
        self._data["last_task"].pop(uid, None)
        rebalance(self._data["groups"], self._data["points"])
        self._persist()
        return True
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_store.py -v`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add chores_store.py tests/test_chores_store.py
git commit -m "feat: ChoresStore join/leave/rejoin with group-min points + rebalance"
```

---

## Task 9: `ChoresStore` — week recording, done flags, catch-up guard

**Files:**
- Modify: `chores_store.py`
- Test: `tests/test_chores_store.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_chores_store.py`:

```python
def test_record_assignment_sets_week_points_and_guard(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4"])
    s.record_assignment("2026-W27", "A",
                        {"1": "sweep", "2": "sweep", "3": "mop", "4": "wash"})
    cw = s.current_week()
    assert cw["iso_week"] == "2026-W27"
    assert cw["done"] == {"1": False, "2": False, "3": False, "4": False}
    assert s._data["points"]["1"] == 2          # sweep weight
    assert s._data["last_task"]["4"] == "wash"
    assert s.needs_assignment("2026-W27") is False
    assert s.needs_assignment("2026-W28") is True


def test_mark_done_is_idempotent(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4"])
    s.record_assignment("2026-W27", "A",
                        {"1": "sweep", "2": "sweep", "3": "mop", "4": "wash"})
    assert s.mark_done("3") is True
    assert s.current_week()["done"]["3"] is True
    assert s.mark_done("3") is True             # second tap: still True, no error
    assert s.mark_done("999") is False          # not in this week


def test_record_assignment_archives_previous_week_to_history(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4"])
    s.record_assignment("2026-W27", "A",
                        {"1": "sweep", "2": "sweep", "3": "mop", "4": "wash"})
    s.record_assignment("2026-W28", "B",
                        {"1": "mop", "2": "wash", "3": "sweep", "4": "sweep"})
    assert len(s._data["history"]) == 1
    assert s._data["history"][0]["iso_week"] == "2026-W27"
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_store.py -v`
Expected: FAIL — `AttributeError: ... 'record_assignment'`.

- [ ] **Step 3: Implement**

Append to the `ChoresStore` class:

```python
    # ---- weekly cycle ----
    def needs_assignment(self, iso_week):
        return self._data.get("last_assigned_iso_week") != iso_week

    def needs_reminder(self, iso_week):
        return self._data.get("last_reminded_iso_week") != iso_week

    def mark_reminded(self, iso_week):
        self._data["last_reminded_iso_week"] = iso_week
        self._persist()

    def record_assignment(self, iso_week, duty_group, assignments):
        """Persist a freshly computed week: archive the previous week to history,
        add each member's task weight to their points, store last_task, and set
        the new current_week with all-False done flags + the catch-up marker."""
        prev = self._data.get("current_week")
        if prev:
            self._data["history"].append(prev)
        for uid, task in assignments.items():
            uid = str(uid)
            for t in str(task).split("+"):
                self._data["points"][uid] = self._data["points"].get(uid, 0) + self.weights.get(t, 0)
            self._data["last_task"][uid] = task
        self._data["current_week"] = {
            "iso_week": iso_week,
            "duty_group": duty_group,
            "assignments": {str(u): t for u, t in assignments.items()},
            "done": {str(u): False for u in assignments},
        }
        self._data["last_assigned_iso_week"] = iso_week
        self._persist()

    def mark_done(self, uid):
        uid = str(uid)
        cw = self._data.get("current_week")
        if not cw or uid not in cw["done"]:
            return False
        cw["done"][uid] = True   # idempotent
        self._persist()
        return True

    # ---- reads for handlers ----
    def current_week(self):
        return self._data.get("current_week")

    def points_table(self):
        return dict(self._data["points"])

    def last_task_table(self):
        return dict(self._data["last_task"])

    def name_of(self, uid):
        return self._data["names"].get(str(uid), str(uid))
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_store.py -v`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add chores_store.py tests/test_chores_store.py
git commit -m "feat: ChoresStore week recording, done flags, catch-up guard"
```

---

## Task 10: `chores_bot.py` — pure render helpers

**Files:**
- Create: `chores_bot.py`
- Test: `tests/test_chores_render.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_chores_render.py`:

```python
from chores_bot import render_chores_card, render_points, member_help_text, admin_help_text


NAMES = {"1": "Ali", "2": "Sam", "3": "Jo", "4": "Mickey"}


def name_of(uid):
    return NAMES.get(uid, uid)


def test_render_chores_card_groups_people_by_task_with_ticks():
    cw = {
        "iso_week": "2026-W27", "duty_group": "A",
        "assignments": {"1": "sweep", "2": "sweep", "3": "mop", "4": "wash"},
        "done": {"1": True, "2": False, "3": False, "4": True},
    }
    out = render_chores_card(cw, name_of, next_group="B")
    assert "Week 2026-W27" in out and "Group A on duty" in out
    assert "Ali ✅" in out and "Sam ⬜" in out
    assert "Mickey ✅" in out
    assert "Next week: Group B" in out


def test_render_chores_card_handles_no_week():
    assert "No chores" in render_chores_card(None, name_of, next_group="A")


def test_render_points_lists_each_person():
    out = render_points({"1": 7, "3": 5}, name_of,
                        groups={"A": ["1"], "B": ["3"]})
    assert "Ali" in out and "7" in out
    assert "Jo" in out and "5" in out


def test_help_texts_have_section_titles():
    m = member_help_text()
    assert "Electricity Bill" in m and "Chores" in m and "/chores" in m
    a = admin_help_text()
    assert "Admin" in a and "/groups" in a and "/chores_points" in a
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/test_chores_render.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'chores_bot'`.

- [ ] **Step 3: Create `chores_bot.py` with the render helpers**

```python
"""Telegram glue for the chores feature: pure render helpers (tested here),
thin command/callback handlers, and the hourly heartbeat that drives weekly
assignment + reminders. Decision logic lives in chores_scheduler/chores_store.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from chores_scheduler import (
    assign_week, duty_group_for, iso_week_of, assignment_due, reminder_due,
)

TASK_EMOJI = {"sweep": "🧹", "mop": "🪣", "wash": "🧼"}
TASK_NAME = {"sweep": "Sweeping", "mop": "Mopping", "wash": "Washing"}
ORDER = ("sweep", "mop", "wash")


def _task_label(task):
    """'sweep+mop' -> '🧹 Sweeping + 🪣 Mopping'; single task -> '🧹 Sweeping'."""
    return " + ".join(f"{TASK_EMOJI.get(t, '•')} {TASK_NAME.get(t, t)}"
                      for t in str(task).split("+"))


def render_chores_card(cw, name_of, next_group):
    if not cw:
        return "🧽 No chores assigned yet — the next round starts Monday 8am."
    lines = [f"🧽 Chores — Week {cw['iso_week']} — Group {cw['duty_group']} on duty"]
    by_task = {}
    for uid, task in cw["assignments"].items():
        by_task.setdefault(task, []).append(uid)
    # show base tasks in fixed order first, then any combined/degenerate tasks
    ordered = [t for t in ORDER if t in by_task] + [t for t in by_task if t not in ORDER]
    for task in ordered:
        who = " , ".join(
            f"{name_of(uid)} {'✅' if cw['done'].get(uid) else '⬜'}"
            for uid in by_task[task]
        )
        lines.append(f"  {_task_label(task)} — {who}")
    lines.append(f"Next week: Group {next_group}")
    return "\n".join(lines)


def render_points(points, name_of, groups):
    lines = ["📊 Chore points (higher = done more)"]
    for g in ("A", "B"):
        lines.append(f"*Group {g}*")
        members = sorted(groups.get(g, []), key=lambda u: -points.get(u, 0))
        for uid in members:
            lines.append(f"  {name_of(uid)}: {points.get(uid, 0)}")
    return "\n".join(lines)


def member_help_text():
    return (
        "🧾 *Electricity Bill*\n"
        "  /start — register your room (one-time; also enrolls you in chores)\n"
        "  /br /sr1 /sr2 — submit your room's meter reading\n"
        "  /reading — submit your own room's reading\n\n"
        "🧽 *Chores*\n"
        "  /chores — this week's chores & who's done\n"
        "  (your weekly job + ✅ Done button arrive by DM every Monday)"
    )


def admin_help_text():
    return (
        member_help_text() + "\n\n"
        "🛠 *Admin — Bills*\n"
        "  /newbill /status /preview /send /headcount /people\n"
        "🛠 *Admin — Chores*\n"
        "  /groups — view & manage chore groups\n"
        "  /chores_points — fairness audit (cumulative points)"
    )
```

- [ ] **Step 4: Run to verify pass**

Run: `pytest tests/test_chores_render.py -v`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add chores_bot.py tests/test_chores_render.py
git commit -m "feat: chores render helpers (card, points, help) with tests"
```

---

## Task 11: `chores_bot.py` — the weekly engine functions (assign + remind)

**Files:**
- Modify: `chores_bot.py`

These functions are async (they send Telegram messages) and are verified by manual smoke test in Task 14, not unit tests — they're the thin orchestration layer over the tested store/scheduler.

- [ ] **Step 1: Add the Done-button factory and the send/assign/remind coroutines**

Append to `chores_bot.py`:

```python
def _done_button():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✅ Done", callback_data="chore_done")]]
    )


async def _dm_assignments(context, store, cw):
    """DM each assigned member their task + a ✅ Done button. Per-user failures
    (member never opened the bot) are collected, never abort the run."""
    failed = []
    for uid, task in cw["assignments"].items():
        text = (f"{_task_label(task)} — that's your chore this week "
                f"(Group {cw['duty_group']}, {cw['iso_week']}).\nTap ✅ when done.")
        try:
            await context.bot.send_message(chat_id=int(uid), text=text,
                                           reply_markup=_done_button())
        except Exception:  # noqa: BLE001 — same tolerance as cmd_send
            failed.append(store.name_of(uid))
    return failed


async def run_weekly_assignment(context, store, group_chat_id, now=None):
    """Idempotent: assign the current ISO week if not already done, persist, DM
    everyone, and post a group summary. Safe to call from heartbeat or startup."""
    now = now or datetime.now(ZoneInfo(_tz(context)))
    iso = iso_week_of(now)
    if not (assignment_due(now) and store.needs_assignment(iso)):
        return
    duty = duty_group_for(iso)
    members = store.all_members()[duty]
    if not members:
        return
    assignments = assign_week(members, store.points_table(),
                              store.last_task_table(), store.weights)
    store.record_assignment(iso, duty, assignments)
    cw = store.current_week()
    failed = await _dm_assignments(context, store, cw)
    if group_chat_id:
        summary = render_chores_card(cw, store.name_of, _next_group(duty))
        await context.bot.send_message(chat_id=group_chat_id, text=summary)
    if failed and group_chat_id:
        await context.bot.send_message(
            chat_id=group_chat_id,
            text="⚠️ Couldn't DM (ask them to /start): " + ", ".join(failed))


async def run_reminders(context, store, now=None):
    """Sunday nudge: DM duty-group members who haven't ticked Done yet."""
    now = now or datetime.now(ZoneInfo(_tz(context)))
    iso = iso_week_of(now)
    cw = store.current_week()
    if not (reminder_due(now) and cw and store.needs_reminder(iso)):
        return
    for uid, done in cw["done"].items():
        if done:
            continue
        task = cw["assignments"].get(uid, "")
        try:
            await context.bot.send_message(
                chat_id=int(uid),
                text=f"⏰ Reminder: {_task_label(task)} still needs doing today. Tap ✅ when done.",
                reply_markup=_done_button())
        except Exception:  # noqa: BLE001
            pass
    store.mark_reminded(iso)


def _next_group(duty, order=("A", "B")):
    return order[1] if duty == order[0] else order[0]


def _tz(context):
    return context.application.bot_data.get("chores_tz", "Asia/Kuala_Lumpur")
```

- [ ] **Step 2: Verify the module imports**

Run: `python -c "import chores_bot; print('ok')"`
Expected: prints `ok` (no syntax/import errors).

- [ ] **Step 3: Commit**

```bash
git add chores_bot.py
git commit -m "feat: weekly assignment + reminder coroutines (idempotent, DM-tolerant)"
```

---

## Task 12: `chores_bot.py` — command & callback handlers

**Files:**
- Modify: `chores_bot.py`

- [ ] **Step 1: Add the handlers**

Append to `chores_bot.py`:

```python
async def cmd_chores(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Public live status card."""
    store = context.application.bot_data["chores_store"]
    cw = store.current_week()
    duty = cw["duty_group"] if cw else "A"
    await update.message.reply_text(
        render_chores_card(cw, store.name_of, _next_group(duty)))


async def on_chore_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """✅ Done button -> mark the presser's task complete; refresh nothing fancy."""
    query = update.callback_query
    store = context.application.bot_data["chores_store"]
    ok = store.mark_done(query.from_user.id)
    await query.answer("Marked done ✅" if ok else "You have no chore this week.")
    if ok:
        try:
            await query.edit_message_text(
                query.message.text + "\n\n✅ Marked done — thanks!")
        except Exception:  # noqa: BLE001 — message unchanged / too old
            pass


async def cmd_chores_points(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin-only fairness audit."""
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(update.effective_user.id):
        return
    store = context.application.bot_data["chores_store"]
    await update.message.reply_text(
        render_points(store.points_table(), store.name_of, store.all_members()),
        parse_mode="Markdown")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin = context.application.bot_data["is_admin"]
    text = admin_help_text() if is_admin(update.effective_user.id) else member_help_text()
    await update.message.reply_text(text, parse_mode="Markdown")
```

- [ ] **Step 2: Add the `/groups` admin manager (list + move/remove buttons)**

Append to `chores_bot.py`:

```python
def _groups_view(store):
    lines = ["*Chore groups* — tap to move or remove"]
    rows = []
    for g in ("A", "B"):
        members = store.all_members()[g]
        names = ", ".join(store.name_of(u) for u in members) or "(nobody)"
        lines.append(f"*Group {g}*: {names}")
        for uid in members:
            other = "B" if g == "A" else "A"
            rows.append([
                InlineKeyboardButton(f"➡ {store.name_of(uid)} to {other}",
                                     callback_data=f"cgmove:{uid}"),
                InlineKeyboardButton(f"🗑 {store.name_of(uid)}",
                                     callback_data=f"cgdel:{uid}"),
            ])
    return "\n".join(lines), (InlineKeyboardMarkup(rows) if rows else None)


async def cmd_groups(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(update.effective_user.id):
        return
    store = context.application.bot_data["chores_store"]
    text, markup = _groups_view(store)
    await update.message.reply_text(text, reply_markup=markup, parse_mode="Markdown")


async def on_groups_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(query.from_user.id):
        await query.answer("Admins only.", show_alert=True)
        return
    store = context.application.bot_data["chores_store"]
    action, _, uid = query.data.partition(":")
    if action == "cgmove":
        cur = store.group_of(uid)
        if cur:
            other = "B" if cur == "A" else "A"
            store._data["groups"][cur].remove(uid)
            store._data["groups"][other].append(uid)
            store._persist()
        note = "Moved"
    elif action == "cgdel":
        store.on_leave(uid)
        note = "Removed"
    else:
        note = ""
    await query.answer(note)
    text, markup = _groups_view(store)
    try:
        await query.edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
    except Exception:  # noqa: BLE001
        pass
```

- [ ] **Step 3: Verify import**

Run: `python -c "import chores_bot; print('ok')"`
Expected: `ok`.

- [ ] **Step 4: Commit**

```bash
git add chores_bot.py
git commit -m "feat: chores handlers — /chores, Done, /chores_points, /help, /groups"
```

---

## Task 13: `chores_bot.py` — registration hook & JobQueue setup

**Files:**
- Modify: `chores_bot.py`

- [ ] **Step 1: Add the enroll hook and the wiring entrypoint**

Append to `chores_bot.py`:

```python
from telegram.ext import CallbackQueryHandler, CommandHandler


def enroll_on_start(store, uid, name):
    """Called from the bill bot's /start completion: auto-enroll into chores."""
    store.on_join(uid, name)


async def _heartbeat(context: ContextTypes.DEFAULT_TYPE):
    """Hourly: drive on-time + catch-up assignment and the Sunday reminder."""
    store = context.application.bot_data["chores_store"]
    gid = context.application.bot_data.get("group_chat_id")
    await run_weekly_assignment(context, store, gid)
    await run_reminders(context, store)


def register_chores(app, store, group_chat_id, is_admin, tz="Asia/Kuala_Lumpur"):
    """Wire chores into an existing Application. Called from bot.build_application."""
    app.bot_data["chores_store"] = store
    app.bot_data["group_chat_id"] = group_chat_id
    app.bot_data["is_admin"] = is_admin
    app.bot_data["chores_tz"] = tz

    app.add_handler(CommandHandler("chores", cmd_chores))
    app.add_handler(CommandHandler("chores_points", cmd_chores_points))
    app.add_handler(CommandHandler("groups", cmd_groups))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(on_chore_done, pattern=r"^chore_done$"))
    app.add_handler(CallbackQueryHandler(on_groups_action, pattern=r"^cg(move|del):"))

    # Hourly heartbeat; first run shortly after startup so a missed week is
    # caught up on boot. Requires python-telegram-bot[job-queue].
    app.job_queue.run_repeating(_heartbeat, interval=3600, first=10)
```

- [ ] **Step 2: Verify import**

Run: `python -c "import chores_bot; print('ok')"`
Expected: `ok`.

- [ ] **Step 3: Commit**

```bash
git add chores_bot.py
git commit -m "feat: chores registration hook + hourly JobQueue heartbeat wiring"
```

---

## Task 14: Integrate into `bot.py`

**Files:**
- Modify: `bot.py` (imports near top; `on_room_chosen` ~line 158; `on_left_member` ~line 141; `build_application` ~line 601; command menus ~lines 461-476)

- [ ] **Step 1: Import chores modules and build the store**

Near the other imports in `bot.py` (after `from message_generator import generate_messages`), add:

```python
from chores_store import ChoresStore
from chores_bot import register_chores, enroll_on_start
```

After the `STORE = Store(...)` block, add:

```python
CHORES_CFG = CONFIG.get("chores", {})
CHORES_STORE = ChoresStore(
    path=Path(CHORES_CFG.get("data_path", "data/chores.json")),
    weights=CHORES_CFG.get("weights"),
)
```

- [ ] **Step 2: Auto-enroll on `/start` completion**

In `on_room_chosen` (after `STORE.register(user.id, user.full_name, room)`), add:

```python
    enroll_on_start(CHORES_STORE, user.id, user.full_name)
```

- [ ] **Step 3: Auto-leave chores when a member leaves the group**

In `on_left_member` (after the existing `removed, status = STORE.remove_user(left.id)`), add:

```python
    CHORES_STORE.on_leave(left.id)
```

- [ ] **Step 4: One-time backfill of existing members on startup**

In `build_application()` (just before `return app`), add a backfill of anyone already registered who isn't yet in a chore group:

```python
    # One-time: enroll already-registered roommates into balanced chore groups.
    existing = [str(u["id"]) for u in STORE.all_users()]
    if existing and all(CHORES_STORE.group_of(u) is None for u in existing):
        CHORES_STORE.backfill(existing)
```

- [ ] **Step 5: Register chores handlers + JobQueue**

Also in `build_application()` before `return app`, add:

```python
    register_chores(
        app, CHORES_STORE,
        group_chat_id=_group_id(),
        is_admin=is_admin,
        tz=CHORES_CFG.get("timezone", "Asia/Kuala_Lumpur"),
    )
```

- [ ] **Step 6: Verify the whole thing imports and tests still pass**

Run: `python -c "import bot; print('bot ok')"`
Expected: `bot ok` (set a dummy `TELEGRAM_BOT_TOKEN` env var if `build_application` is invoked at import — it is not; import only).
Run: `pytest -v`
Expected: all chores + existing tests pass.

- [ ] **Step 7: Commit**

```bash
git add bot.py
git commit -m "feat: wire chores into bot.py — enroll on /start, leave-clean, backfill, JobQueue"
```

---

## Task 15: Grouped command menu + `/help` in the dropdown

**Files:**
- Modify: `bot.py` (`_public_command_list` ~line 461, `_admin_command_list` ~line 469)

- [ ] **Step 1: Update the public command list (emoji-grouped order)**

Replace `_public_command_list` in `bot.py` with:

```python
def _public_command_list():
    cmds = [BotCommand("start", "🧾 Register your room (+ enrolls you in chores)")]
    cmds.append(BotCommand("reading", "🧾 Submit your room's meter reading"))
    for cmd, room in CONFIG.get("room_commands", {}).items():
        cmds.append(BotCommand(cmd, f"🧾 Submit {room} meter reading"))
    cmds.append(BotCommand("chores", "🧽 This week's chores & who's done"))
    cmds.append(BotCommand("help", "ℹ️ Show all commands by section"))
    return cmds
```

- [ ] **Step 2: Update the admin command list (🛠-tagged, chores admin appended)**

Replace `_admin_command_list` with:

```python
def _admin_command_list():
    return _public_command_list() + [
        BotCommand("newbill", "🛠 Open a billing cycle"),
        BotCommand("status", "🛠 Who has submitted readings"),
        BotCommand("preview", "🛠 Preview everyone's amount"),
        BotCommand("send", "🛠 Send bill results"),
        BotCommand("headcount", "🛠 Set a room's headcount"),
        BotCommand("people", "🛠 Manage people & admins"),
        BotCommand("groups", "🛠 Manage chore groups"),
        BotCommand("chores_points", "🛠 Chore fairness audit"),
    ]
```

- [ ] **Step 3: Verify import + tests**

Run: `python -c "import bot; print('ok')"` then `pytest -v`
Expected: `ok`; all tests pass.

- [ ] **Step 4: Commit**

```bash
git add bot.py
git commit -m "feat: emoji-grouped command menu + /help entry"
```

---

## Task 16: Deploy — single systemd service & docs

**Files:**
- Modify: `DEPLOY.md`

- [ ] **Step 1: Document the single-service deployment**

Append a section to `DEPLOY.md`:

````markdown
## Always-on host (chores reliability)

The bot runs **one process** (bills + chores share `bot.py` and one token), so
it deploys as **one** systemd service. Recommended host: Oracle Cloud Always
Free **AMD x86 `VM.Standard.E2.1.Micro`**, account upgraded to Pay-As-You-Go
(stays $0 within free limits; removes idle reclamation). Long-polling needs no
inbound ports.

`/etc/systemd/system/housebot.service`:

```ini
[Unit]
Description=House Telegram Bot (bills + chores)
After=network-online.target
Wants=network-online.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/Electricity-Bill-Splitter
ExecStart=/home/ubuntu/Electricity-Bill-Splitter/.venv/bin/python bot.py
Restart=always
RestartSec=5
Environment=TZ=Asia/Kuala_Lumpur

[Install]
WantedBy=multi-user.target
```

```bash
sudo timedatectl set-timezone Asia/Kuala_Lumpur   # so Monday 08:00 fires right
sudo systemctl daemon-reload
sudo systemctl enable --now housebot
journalctl -u housebot -f                          # live logs
```

The hourly heartbeat means that even if the host was off at Monday 08:00, the
assignment goes out on next boot (catch-up); it is never assigned twice.
````

- [ ] **Step 2: Commit**

```bash
git add DEPLOY.md
git commit -m "docs: single systemd service deploy for bills+chores"
```

---

## Task 17: Full verification

- [ ] **Step 1: Run the whole test suite**

Run: `pytest -v`
Expected: all chores tests (`test_chores_scheduler.py`, `test_chores_store.py`, `test_chores_render.py`) and all pre-existing bill-bot tests pass.

- [ ] **Step 2: Multi-week fairness sanity print (manual)**

Run:
```bash
python -c "from chores_scheduler import assign_week, WEIGHTS; \
m=['1','2','3','4']; p={x:0 for x in m}; lt={}; \
import collections; \
[ ( (a:=assign_week(m,p,lt,WEIGHTS)), [p.__setitem__(u, p[u]+sum(WEIGHTS[t] for t in a[u].split('+'))) or lt.__setitem__(u,a[u]) for u in a] ) for _ in range(20)]; \
print('points spread:', max(p.values())-min(p.values()), p)"
```
Expected: `points spread: 0` or `1`.

- [ ] **Step 3: Live smoke test (manual, requires a test bot token)**

With a `.env` `TELEGRAM_BOT_TOKEN` and a `config.json` containing the `chores`
block, run `python bot.py`. In a test group + DM:
- `/start` → pick room → confirm you land in a chore group (check `data/chores.json`).
- Temporarily set the heartbeat to fire (e.g. edit `data/chores.json` so
  `last_assigned_iso_week` is `null`) and confirm within a minute you get a DM
  with the ✅ Done button and the group gets a summary card.
- Tap ✅ Done → `/chores` shows your ✅.
- As admin: `/chores_points` shows points; `/groups` lists both groups with
  move/remove buttons; `/help` shows the titled sections.

- [ ] **Step 4: Final commit (if any smoke-fix needed)**

```bash
git add -A
git commit -m "fix: chores smoke-test adjustments"
```

---

## Self-review notes (coverage map)

| Spec requirement | Task(s) |
|---|---|
| `slots_for` n=3/4/5 + degenerate | 2, 5 |
| Points + no-repeat engine, fairness ≤1, parity-trap | 4 |
| ISO-week duty alternation | 3 |
| Catch-up time windows (Mon 8am / Sun 9am) | 3, 11, 13 |
| `rebalance` within-one, keeps points | 6 |
| `backfill_split` balanced, deterministic | 6, 7 |
| join/leave/rejoin group-min points | 8 |
| week recording, done flags, catch-up guard | 9 |
| `/chores` card, `/chores_points`, `/help`, `/groups`, Done | 10, 12 |
| DM + group summary, DM-failure tolerance | 11 |
| Sunday reminder | 11, 13 |
| `/start`-only registration + one-time backfill | 8, 14 |
| Leave auto-clean | 14 |
| Emoji-grouped menu + `/help` | 15 |
| Single-service deploy (Oracle AMD x86) | 16 |
| Config block + job-queue extra | 1 |
