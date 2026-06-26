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
