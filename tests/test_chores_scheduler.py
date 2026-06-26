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
