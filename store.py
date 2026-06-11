"""JSON-backed persistence for the Telegram bill bot.

Two files:
  registry.json  — Telegram user id -> {name, room}
  cycle.json     — the current billing cycle (bill, readings, people override)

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
    def __init__(self, registry_path, cycle_path, rooms, room_people_default):
        self.registry_path = registry_path
        self.cycle_path = cycle_path
        self.rooms = rooms
        self.room_people_default = room_people_default
        self._registry = _load(registry_path, {"users": {}})
        self._cycle = _load(cycle_path, {"open": False, "readings": {}})

    # ---- registry ----
    def register(self, user_id, name, room):
        self._registry["users"][str(user_id)] = {"name": name, "room": room}
        _save(self.registry_path, self._registry)

    def room_of(self, user_id):
        u = self._registry["users"].get(str(user_id))
        return u["room"] if u else None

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

    def open_cycle(self):
        self._cycle = {"open": True, "opened_at": _now(), "readings": {}, "people_override": {}}
        _save(self.cycle_path, self._cycle)

    def close_cycle(self):
        self._cycle["open"] = False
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
