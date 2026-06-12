from pathlib import Path

from store import Store


def make_store(tmp_path, admin_seed=None):
    return Store(
        registry_path=tmp_path / "registry.json",
        cycle_path=tmp_path / "cycle.json",
        rooms=["Big Room", "Single Room", "Small Room"],
        room_people_default={"Big Room": 3, "Single Room": 1, "Small Room": 3},
        admin_seed=admin_seed,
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


def test_admin_seed_and_persistence(tmp_path):
    s = make_store(tmp_path, admin_seed=[111, 222])
    assert s.is_admin(111) and s.is_admin(222)
    assert not s.is_admin(333)
    # config seed only applies once: a new instance with a different seed keeps the saved list
    s2 = make_store(tmp_path, admin_seed=[999])
    assert sorted(s2.list_admins()) == [111, 222]
    assert not s2.is_admin(999)


def test_add_and_remove_admin(tmp_path):
    s = make_store(tmp_path, admin_seed=[111])
    assert s.add_admin(222) is True
    assert s.add_admin(222) is False  # already admin
    assert sorted(s.list_admins()) == [111, 222]
    ok, reason = s.remove_admin(111)
    assert ok and reason == "removed"
    assert s.list_admins() == [222]


def test_cannot_remove_last_admin(tmp_path):
    s = make_store(tmp_path, admin_seed=[111])
    ok, reason = s.remove_admin(111)
    assert ok is False and reason == "last admin"
    assert s.list_admins() == [111]


def test_self_stepdown_persists(tmp_path):
    s = make_store(tmp_path, admin_seed=[111, 222])
    ok, _ = s.remove_admin(111)  # admin demotes self
    assert ok
    s2 = make_store(tmp_path, admin_seed=[111, 222])  # restart re-reads saved list, not seed
    assert s2.list_admins() == [222]
    assert not s2.is_admin(111)


def test_remove_user_by_id_and_name(tmp_path):
    s = make_store(tmp_path, admin_seed=[1])
    s.register(111, "Alice", "Big Room")
    s.register(222, "Bob", "Small Room")
    removed, status = s.remove_user(111)
    assert status == "removed" and removed["name"] == "Alice"
    assert s.room_of(111) is None
    removed, status = s.remove_user("bob")  # case-insensitive name
    assert status == "removed" and removed["id"] == 222


def test_remove_user_not_found_and_ambiguous(tmp_path):
    s = make_store(tmp_path, admin_seed=[1])
    s.register(111, "Sam", "Big Room")
    s.register(222, "Sam", "Small Room")
    assert s.remove_user("Nobody") == (None, "not found")
    assert s.remove_user("Sam") == (None, "ambiguous")


def test_open_cycle_keep_bill(tmp_path):
    s = make_store(tmp_path, admin_seed=[1])
    s.open_cycle()
    s.set_bill({"total_amount": 100, "total_kwh": 200})
    s.record_reading("Big Room", 5, "x")
    # PDF-first then /newbill: keep_bill preserves the bill but clears readings
    s.open_cycle(keep_bill=True)
    assert s.cycle()["bill"]["total_amount"] == 100
    assert s.cycle()["readings"] == {}
    # plain open clears the bill
    s.open_cycle()
    assert "bill" not in s.cycle()


def test_no_bill_carryover_after_close(tmp_path):
    s = make_store(tmp_path, admin_seed=[1])
    s.open_cycle()
    s.set_bill({"total_amount": 999, "total_kwh": 100})
    s.close_cycle()
    assert "bill" not in s.cycle()  # finished month leaves nothing
    # even an accidental keep_bill=True after close carries no old bill
    s.open_cycle(keep_bill=True)
    assert "bill" not in s.cycle()
