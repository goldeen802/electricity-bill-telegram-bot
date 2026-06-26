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
