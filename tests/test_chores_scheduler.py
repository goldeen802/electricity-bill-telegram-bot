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
