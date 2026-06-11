from pathlib import Path

from store import Store


def make_store(tmp_path):
    return Store(
        registry_path=tmp_path / "registry.json",
        cycle_path=tmp_path / "cycle.json",
        rooms=["Big Room", "Single Room", "Small Room"],
        room_people_default={"Big Room": 3, "Single Room": 1, "Small Room": 3},
    )


def test_register_and_lookup(tmp_path):
    s = make_store(tmp_path)
    s.register(111, "Alice", "Big Room")
    s.register(222, "Bob", "Big Room")
    assert s.room_of(111) == "Big Room"
    assert sorted(u["name"] for u in s.users_in_room("Big Room")) == ["Alice", "Bob"]
    # persisted across instances
    s2 = make_store(tmp_path)
    assert s2.room_of(222) == "Big Room"


def test_headcount_priority_override_then_registered_then_default(tmp_path):
    s = make_store(tmp_path)
    # default when nobody registered and no override
    assert s.headcount("Small Room") == (3, "config default")
    # registered count wins over default
    s.register(1, "A", "Small Room")
    s.register(2, "B", "Small Room")
    assert s.headcount("Small Room") == (2, "registrations")
    # override wins over everything
    s.set_people_override("Small Room", 5)
    assert s.headcount("Small Room") == (5, "admin override")


def test_cycle_open_record_close(tmp_path):
    s = make_store(tmp_path)
    s.open_cycle()
    s.set_bill({"total_amount": 520.05, "total_kwh": 1056})
    s.record_reading("Big Room", 3448.1, "Alice")
    c = s.cycle()
    assert c["open"] is True
    assert c["bill"]["total_kwh"] == 1056
    assert c["readings"]["Big Room"]["kwh"] == 3448.1
    assert s.missing_rooms() == ["Single Room", "Small Room"]
    s.close_cycle()
    assert s.cycle()["open"] is False
