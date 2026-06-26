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
