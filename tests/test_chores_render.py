from chores_bot import render_chores_card, render_points, member_help_text, admin_help_text


NAMES = {"1": "Ali", "2": "Sam", "3": "Jo", "4": "Mickey"}


def name_of(uid):
    return NAMES.get(uid, uid)


def test_render_chores_card_groups_people_by_task_with_ticks():
    cw = {
        "iso_week": "2026-W27", "duty_group": "A",
        "assignments": {"1": "sweep", "2": "sweep", "3": "mop", "4": "wash"},
        "done": {"1": True, "2": False, "3": False, "4": True},
    }
    out = render_chores_card(cw, name_of, next_group="B")
    assert "Week 2026-W27" in out and "Group A on duty" in out
    assert "Ali ✅" in out and "Sam ⬜" in out
    assert "Mickey ✅" in out
    assert "Next week: Group B" in out


def test_render_chores_card_handles_no_week():
    assert "No chores" in render_chores_card(None, name_of, next_group="A")


def test_render_points_lists_each_person():
    out = render_points({"1": 7, "3": 5}, name_of,
                        groups={"A": ["1"], "B": ["3"]})
    assert "Ali" in out and "7" in out
    assert "Jo" in out and "5" in out


def test_help_texts_have_section_titles():
    m = member_help_text()
    assert "Electricity Bill" in m and "Chores" in m and "/chores" in m
    a = admin_help_text()
    assert "Admin" in a and "/groups" in a and "/chores_points" in a
