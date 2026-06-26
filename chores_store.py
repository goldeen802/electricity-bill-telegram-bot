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

    def move(self, uid, to_group):
        """Admin override: permanently move a member to another group (keeps
        their points). Intentionally does NOT auto-rebalance — the admin's
        choice stands; the Monday job and join/leave events rebalance
        defensively. Returns True if moved."""
        uid = str(uid)
        cur = self.group_of(uid)
        if cur is None or to_group not in self._data["groups"] or cur == to_group:
            return False
        self._data["groups"][cur].remove(uid)
        self._data["groups"][to_group].append(uid)
        self._persist()
        return True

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
