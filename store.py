"""JSON-backed persistence for the Telegram bill bot.

Two files:
  registry.json  — {"users": {id -> {name, room}}, "admins": [ids]}
  cycle.json     — the current billing cycle (bill, readings, people override)

The admin list is seeded once from config (admin_user_ids) the first time, then
managed from the phone via /addadmin, /removeadmin, /stepdown — never needs a
config edit afterward.

Headcount resolution order: admin override > registered count > config default.
"""
import json
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _load(path, default):
    p = Path(path)
    if not p.exists():
        return dict(default)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


class Store:
    def __init__(self, registry_path, cycle_path, rooms, room_people_default, admin_seed=None):
        self.registry_path = registry_path
        self.cycle_path = cycle_path
        self.rooms = rooms
        self.room_people_default = room_people_default
        self._registry = _load(registry_path, {"users": {}})
        self._cycle = _load(cycle_path, {"open": False, "readings": {}})
        # Seed the admin list from config ONCE; afterwards it is phone-managed.
        if "admins" not in self._registry:
            self._registry["admins"] = [int(x) for x in (admin_seed or []) if x]
            _save(self.registry_path, self._registry)

    # ---- admins ----
    def list_admins(self):
        return [int(x) for x in self._registry.get("admins", [])]

    def is_admin(self, user_id):
        return int(user_id) in self.list_admins()

    def add_admin(self, user_id):
        """Add an admin. Returns True if added, False if already an admin."""
        admins = self.list_admins()
        if int(user_id) in admins:
            return False
        admins.append(int(user_id))
        self._registry["admins"] = admins
        _save(self.registry_path, self._registry)
        return True

    def remove_admin(self, user_id):
        """Remove an admin. Returns (ok, reason). Refuses to remove the last one."""
        admins = self.list_admins()
        uid = int(user_id)
        if uid not in admins:
            return False, "not an admin"
        if len(admins) <= 1:
            return False, "last admin"
        admins.remove(uid)
        self._registry["admins"] = admins
        _save(self.registry_path, self._registry)
        return True, "removed"

    # ---- registry ----
    def register(self, user_id, name, room):
        self._registry["users"][str(user_id)] = {"name": name, "room": room}
        _save(self.registry_path, self._registry)

    def room_of(self, user_id):
        u = self._registry["users"].get(str(user_id))
        return u["room"] if u else None

    def all_users(self):
        return [
            {"id": int(uid), "name": u["name"], "room": u["room"]}
            for uid, u in self._registry["users"].items()
        ]

    def remove_user(self, identifier):
        """Remove a registration by numeric id or exact (case-insensitive) name.

        Returns (removed_user|None, status) where status is
        'removed' | 'not found' | 'ambiguous'.
        """
        users = self._registry["users"]
        key = str(identifier)
        if key in users:
            removed = users.pop(key)
            _save(self.registry_path, self._registry)
            return {"id": int(key), **removed}, "removed"
        matches = [
            (uid, u) for uid, u in users.items()
            if u["name"].lower() == str(identifier).lower()
        ]
        if len(matches) == 1:
            uid, u = matches[0]
            users.pop(uid)
            _save(self.registry_path, self._registry)
            return {"id": int(uid), **u}, "removed"
        if len(matches) > 1:
            return None, "ambiguous"
        return None, "not found"

    def users_in_room(self, room):
        return [
            {"id": int(uid), "name": u["name"]}
            for uid, u in self._registry["users"].items()
            if u["room"] == room
        ]

    def registered_count(self, room):
        return len(self.users_in_room(room))

    def headcount(self, room):
        """Return (count, source_label)."""
        override = self._cycle.get("people_override", {}).get(room)
        if override is not None:
            return int(override), "admin override"
        registered = self.registered_count(room)
        if registered > 0:
            return registered, "registrations"
        return int(self.room_people_default.get(room, 0)), "config default"

    def people_map(self):
        return {room: self.headcount(room)[0] for room in self.rooms}

    # ---- cycle ----
    def cycle(self):
        return self._cycle

    def open_cycle(self, keep_bill=False):
        """Start a fresh cycle (readings cleared). If keep_bill, carry over a bill
        already attached (e.g. when the PDF was forwarded before /newbill)."""
        bill = self._cycle.get("bill") if keep_bill else None
        self._cycle = {"open": True, "opened_at": _now(), "readings": {}, "people_override": {}}
        if bill is not None:
            self._cycle["bill"] = bill
        _save(self.cycle_path, self._cycle)

    def close_cycle(self):
        self._cycle["open"] = False
        self._cycle.pop("bill", None)  # finished month leaves no bill behind
        _save(self.cycle_path, self._cycle)

    def set_bill(self, bill):
        self._cycle["bill"] = bill
        _save(self.cycle_path, self._cycle)

    def record_reading(self, room, kwh, by):
        self._cycle.setdefault("readings", {})[room] = {"kwh": kwh, "by": by, "at": _now()}
        _save(self.cycle_path, self._cycle)

    def set_people_override(self, room, count):
        self._cycle.setdefault("people_override", {})[room] = int(count)
        _save(self.cycle_path, self._cycle)

    def missing_rooms(self):
        have = set(self._cycle.get("readings", {}).keys())
        return [r for r in self.rooms if r not in have]
