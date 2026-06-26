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


def _done_button():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✅ Done", callback_data="chore_done")]]
    )


async def _dm_assignments(context, store, cw):
    """DM each assigned member their task + a ✅ Done button. Per-user failures
    (member never opened the bot) are collected, never abort the run."""
    failed = []
    for uid, task in cw["assignments"].items():
        text = (f"{_task_label(task)} — that's your chore this week "
                f"(Group {cw['duty_group']}, {cw['iso_week']}).\nTap ✅ when done.")
        try:
            await context.bot.send_message(chat_id=int(uid), text=text,
                                           reply_markup=_done_button())
        except Exception:  # noqa: BLE001 — same tolerance as cmd_send
            failed.append(store.name_of(uid))
    return failed


async def run_weekly_assignment(context, store, group_chat_id, now=None):
    """Idempotent: assign the current ISO week if not already done, persist, DM
    everyone, and post a group summary. Safe to call from heartbeat or startup."""
    now = now or datetime.now(ZoneInfo(_tz(context)))
    iso = iso_week_of(now)
    if not (assignment_due(now) and store.needs_assignment(iso)):
        return
    duty = duty_group_for(iso)
    members = store.all_members()[duty]
    if not members:
        return
    assignments = assign_week(members, store.points_table(),
                              store.last_task_table(), store.weights)
    store.record_assignment(iso, duty, assignments)
    cw = store.current_week()
    failed = await _dm_assignments(context, store, cw)
    if group_chat_id:
        summary = render_chores_card(cw, store.name_of, _next_group(duty))
        await context.bot.send_message(chat_id=group_chat_id, text=summary)
    if failed and group_chat_id:
        await context.bot.send_message(
            chat_id=group_chat_id,
            text="⚠️ Couldn't DM (ask them to /start): " + ", ".join(failed))


async def run_reminders(context, store, now=None):
    """Sunday nudge: DM duty-group members who haven't ticked Done yet."""
    now = now or datetime.now(ZoneInfo(_tz(context)))
    iso = iso_week_of(now)
    cw = store.current_week()
    if not (reminder_due(now) and cw and store.needs_reminder(iso)):
        return
    for uid, done in cw["done"].items():
        if done:
            continue
        task = cw["assignments"].get(uid, "")
        try:
            await context.bot.send_message(
                chat_id=int(uid),
                text=f"⏰ Reminder: {_task_label(task)} still needs doing today. Tap ✅ when done.",
                reply_markup=_done_button())
        except Exception:  # noqa: BLE001
            pass
    store.mark_reminded(iso)


def _next_group(duty, order=("A", "B")):
    return order[1] if duty == order[0] else order[0]


def _tz(context):
    return context.application.bot_data.get("chores_tz", "Asia/Kuala_Lumpur")


async def cmd_chores(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Public live status card."""
    store = context.application.bot_data["chores_store"]
    cw = store.current_week()
    duty = cw["duty_group"] if cw else "A"
    await update.message.reply_text(
        render_chores_card(cw, store.name_of, _next_group(duty)))


async def on_chore_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """✅ Done button -> mark the presser's task complete; refresh nothing fancy."""
    query = update.callback_query
    store = context.application.bot_data["chores_store"]
    ok = store.mark_done(query.from_user.id)
    await query.answer("Marked done ✅" if ok else "You have no chore this week.")
    if ok:
        try:
            await query.edit_message_text(
                query.message.text + "\n\n✅ Marked done — thanks!")
        except Exception:  # noqa: BLE001 — message unchanged / too old
            pass


async def cmd_chores_points(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin-only fairness audit."""
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(update.effective_user.id):
        return
    store = context.application.bot_data["chores_store"]
    await update.message.reply_text(
        render_points(store.points_table(), store.name_of, store.all_members()),
        parse_mode="Markdown")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin = context.application.bot_data["is_admin"]
    text = admin_help_text() if is_admin(update.effective_user.id) else member_help_text()
    await update.message.reply_text(text, parse_mode="Markdown")


def _groups_view(store):
    lines = ["*Chore groups* — tap to move or remove"]
    rows = []
    for g in ("A", "B"):
        members = store.all_members()[g]
        names = ", ".join(store.name_of(u) for u in members) or "(nobody)"
        lines.append(f"*Group {g}*: {names}")
        for uid in members:
            other = "B" if g == "A" else "A"
            rows.append([
                InlineKeyboardButton(f"➡ {store.name_of(uid)} to {other}",
                                     callback_data=f"cgmove:{uid}"),
                InlineKeyboardButton(f"🗑 {store.name_of(uid)}",
                                     callback_data=f"cgdel:{uid}"),
            ])
    return "\n".join(lines), (InlineKeyboardMarkup(rows) if rows else None)


async def cmd_groups(update: Update, context: ContextTypes.DEFAULT_TYPE):
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(update.effective_user.id):
        return
    store = context.application.bot_data["chores_store"]
    text, markup = _groups_view(store)
    await update.message.reply_text(text, reply_markup=markup, parse_mode="Markdown")


async def on_groups_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    is_admin = context.application.bot_data["is_admin"]
    if not is_admin(query.from_user.id):
        await query.answer("Admins only.", show_alert=True)
        return
    store = context.application.bot_data["chores_store"]
    action, _, uid = query.data.partition(":")
    if action == "cgmove":
        cur = store.group_of(uid)
        if cur:
            other = "B" if cur == "A" else "A"
            store._data["groups"][cur].remove(uid)
            store._data["groups"][other].append(uid)
            store._persist()
        note = "Moved"
    elif action == "cgdel":
        store.on_leave(uid)
        note = "Removed"
    else:
        note = ""
    await query.answer(note)
    text, markup = _groups_view(store)
    try:
        await query.edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
    except Exception:  # noqa: BLE001
        pass


from telegram.ext import CallbackQueryHandler, CommandHandler


def enroll_on_start(store, uid, name):
    """Called from the bill bot's /start completion: auto-enroll into chores."""
    store.on_join(uid, name)


async def _heartbeat(context: ContextTypes.DEFAULT_TYPE):
    """Hourly: drive on-time + catch-up assignment and the Sunday reminder."""
    store = context.application.bot_data["chores_store"]
    gid = context.application.bot_data.get("group_chat_id")
    await run_weekly_assignment(context, store, gid)
    await run_reminders(context, store)


def register_chores(app, store, group_chat_id, is_admin, tz="Asia/Kuala_Lumpur"):
    """Wire chores into an existing Application. Called from bot.build_application."""
    app.bot_data["chores_store"] = store
    app.bot_data["group_chat_id"] = group_chat_id
    app.bot_data["is_admin"] = is_admin
    app.bot_data["chores_tz"] = tz

    app.add_handler(CommandHandler("chores", cmd_chores))
    app.add_handler(CommandHandler("chores_points", cmd_chores_points))
    app.add_handler(CommandHandler("groups", cmd_groups))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(on_chore_done, pattern=r"^chore_done$"))
    app.add_handler(CallbackQueryHandler(on_groups_action, pattern=r"^cg(move|del):"))

    # Hourly heartbeat; first run shortly after startup so a missed week is
    # caught up on boot. Requires python-telegram-bot[job-queue].
    app.job_queue.run_repeating(_heartbeat, interval=3600, first=10)
