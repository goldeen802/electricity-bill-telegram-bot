"""Telegram glue for the chores feature: pure render helpers (tested here),
thin command/callback handlers, and the hourly heartbeat that drives weekly
assignment + reminders. Decision logic lives in chores_scheduler/chores_store.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from chores_scheduler import (
    assign_week, duty_group_for, iso_week_of, assignment_due, reminder_due,
)

TASK_EMOJI = {"sweep": "🧹", "mop": "🪣", "wash": "🧼"}
TASK_NAME = {"sweep": "Sweeping", "mop": "Mopping", "wash": "Washing"}
ORDER = ("sweep", "mop", "wash")


def _task_label(task):
    """'sweep+mop' -> '🧹 Sweeping + 🪣 Mopping'; single task -> '🧹 Sweeping'."""
    return " + ".join(f"{TASK_EMOJI.get(t, '•')} {TASK_NAME.get(t, t)}"
                      for t in str(task).split("+"))


def render_chores_card(cw, name_of, next_group):
    if not cw:
        return "🧽 No chores assigned yet — the next round starts Monday 8am."
    lines = [f"🧽 Chores — Week {cw['iso_week']} — Group {cw['duty_group']} on duty"]
    by_task = {}
    for uid, task in cw["assignments"].items():
        by_task.setdefault(task, []).append(uid)
    # show base tasks in fixed order first, then any combined/degenerate tasks
    ordered = [t for t in ORDER if t in by_task] + [t for t in by_task if t not in ORDER]
    for task in ordered:
        who = " , ".join(
            f"{name_of(uid)} {'✅' if cw['done'].get(uid) else '⬜'}"
            for uid in by_task[task]
        )
        lines.append(f"  {_task_label(task)} — {who}")
    lines.append(f"Next week: Group {next_group}")
    return "\n".join(lines)


def render_points(points, name_of, groups):
    lines = ["📊 Chore points (higher = done more)"]
    for g in ("A", "B"):
        lines.append(f"*Group {g}*")
        members = sorted(groups.get(g, []), key=lambda u: -points.get(u, 0))
        for uid in members:
            lines.append(f"  {name_of(uid)}: {points.get(uid, 0)}")
    return "\n".join(lines)


def member_help_text():
    return (
        "🧾 *Electricity Bill*\n"
        "  /start — register your room (one-time; also enrolls you in chores)\n"
        "  /br /sr1 /sr2 — submit your room's meter reading\n"
        "  /reading — submit your own room's reading\n\n"
        "🧽 *Chores*\n"
        "  /chores — this week's chores & who's done\n"
        "  (your weekly job + ✅ Done button arrive by DM every Monday)"
    )


def admin_help_text():
    return (
        member_help_text() + "\n\n"
        "🛠 *Admin — Bills*\n"
        "  /newbill /status /preview /send /headcount /people\n"
        "🛠 *Admin — Chores*\n"
        "  /groups — view & manage chore groups\n"
        "  /chores_points — fairness audit (cumulative points)"
    )
