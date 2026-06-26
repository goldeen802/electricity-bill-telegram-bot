from chores_store import ChoresStore


def make_store(tmp_path):
    return ChoresStore(path=tmp_path / "chores.json")


def test_move_relocates_member_and_persists(tmp_path):
    s = make_store(tmp_path)
    s.backfill(["1", "2", "3", "4"])      # A:[1,3]  B:[2,4]
    g = s.group_of("1")
    other = "B" if g == "A" else "A"
    assert s.move("1", other) is True
    assert s.group_of("1") == other
    assert s.move("1", other) is False    # already there -> no-op
    # persisted across reload
    assert make_store(tmp_path).group_of("1") == other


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
