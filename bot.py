"""Telegram bill bot — long-polling entry point.

Run: python bot.py   (or pythonw bot.py for hidden auto-start)
Roommates: /start -> pick room. Submit a reading with /reading <n> (your own
room) or the short per-room commands /br <n>, /sr1 <n>, /sr2 <n> (anyone).
Admin (DM): /newbill, forward the TNB PDF, /status, /setreading, /setpeople, /preview, /send.
"""
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import (
    BotCommand,
    BotCommandScopeChat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from store import Store
from bill_parser import BillParser

from datetime import date

from calc import compute_split
from ledger import read_previous_readings, append_cycle
from message_generator import generate_messages

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("billbot")

CONFIG = json.loads(Path("config.json").read_text(encoding="utf-8"))


def _admin_seed():
    """Initial admin ids from config (list admin_user_ids or legacy admin_user_id).
    Used ONLY to seed the store the first time; afterwards admins are phone-managed."""
    ids = CONFIG.get("admin_user_ids")
    if ids is None:
        single = CONFIG.get("admin_user_id")
        ids = [single] if single else []
    return [int(x) for x in ids if x]


STORE = Store(
    registry_path=Path("data/registry.json"),
    cycle_path=Path("data/cycle.json"),
    rooms=CONFIG["rooms"],
    room_people_default=CONFIG["room_people"],
    admin_seed=_admin_seed(),
)


def is_admin(user_id):
    return STORE.is_admin(user_id)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    buttons = [
        [InlineKeyboardButton(room, callback_data=f"room:{room}")]
        for room in CONFIG["rooms"]
    ]
    await update.message.reply_text(
        "Welcome! Tap the room you live in so I know who to bill and where to "
        "send your share:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def on_room_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    room = query.data.split(":", 1)[1]
    user = query.from_user
    STORE.register(user.id, user.full_name, room)
    await query.edit_message_text(
        f"Got it, {user.full_name} — you're registered to *{room}*.\n"
        f"Each month, send your meter reading here or in the group with "
        f"`/reading <number>`.",
        parse_mode="Markdown",
    )


async def cmd_newbill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    STORE.open_cycle()
    await update.message.reply_text(
        "New billing cycle opened. Now forward me the TNB bill PDF, and tell "
        "roommates to send `/reading <number>`."
    )
    group_id = CONFIG["telegram"].get("group_chat_id")
    if group_id:
        await context.bot.send_message(
            chat_id=group_id,
            text="📢 New electricity bill cycle is open!\n"
            + CONFIG["telegram"]["reading_prompt"]
            + "\nSubmit with: /reading <number>",
        )


async def cmd_reading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    room = STORE.room_of(user.id)
    if room is None:
        await update.message.reply_text(
            "I don't know your room yet. DM me /start first to register."
        )
        return
    if not context.args:
        await update.message.reply_text("Usage: /reading 3448.1")
        return
    try:
        value = float(context.args[0])
    except ValueError:
        await update.message.reply_text("That doesn't look like a number. Example: /reading 3448.1")
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
        return
    STORE.record_reading(room, value, user.full_name)
    await update.message.reply_text(f"✅ {room}: {value} kWh recorded ({user.full_name}).")


def _make_room_reading_handler(cmd, room):
    """Build an open-to-everyone handler for a short per-room command (/br, /sr1...)."""
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not STORE.cycle().get("open"):
            await update.message.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
            return
        if not context.args:
            await update.message.reply_text(f"Usage: /{cmd} 3448.1")
            return
        try:
            value = float(context.args[0])
        except ValueError:
            await update.message.reply_text(f"That doesn't look like a number. Example: /{cmd} 3448.1")
            return
        by = update.effective_user.full_name
        STORE.record_reading(room, value, by)
        await update.message.reply_text(f"✅ {room}: {value} kWh recorded ({by}).")

    return handler


async def cmd_setreading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin: key in a reading for ANY room. Usage: /setreading Big Room 3448.1"""
    if not is_admin(update.effective_user.id):
        return
    # Room name may contain spaces; the last token is the reading value.
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /setreading <Room Name> <reading>")
        return
    raw = context.args[-1]
    room = " ".join(context.args[:-1])
    if room not in CONFIG["rooms"]:
        await update.message.reply_text(f"Unknown room '{room}'. Rooms: {', '.join(CONFIG['rooms'])}")
        return
    try:
        value = float(raw)
    except ValueError:
        await update.message.reply_text("That doesn't look like a number. Example: /setreading Big Room 3448.1")
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("No billing cycle is open yet — use /newbill first.")
        return
    STORE.record_reading(room, value, "admin")
    await update.message.reply_text(f"✅ {room}: {value} kWh recorded (admin).")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    cycle = STORE.cycle()
    if not cycle.get("open"):
        await update.message.reply_text("No open cycle. Use /newbill to start one.")
        return
    lines = ["*Cycle status*"]
    bill = cycle.get("bill")
    lines.append(f"Bill: RM {bill['total_amount']} / {bill['total_kwh']} kWh" if bill else "Bill: ⏳ not received")
    for room in CONFIG["rooms"]:
        r = cycle.get("readings", {}).get(room)
        count, source = STORE.headcount(room)
        reading = f"{r['kwh']} kWh ({r['by']})" if r else "❌ missing"
        lines.append(f"• {room}: {reading} — {count} people ({source})")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def on_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    doc = update.message.document
    if not doc or not doc.file_name.lower().endswith(".pdf"):
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("Open a cycle first with /newbill, then send the PDF.")
        return

    parsed_dir = Path(CONFIG["paths"]["parsed"])
    parsed_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = parsed_dir / "bill.pdf"
    tg_file = await doc.get_file()
    await tg_file.download_to_drive(str(pdf_path))

    bill = BillParser().extract_from_pdf(str(pdf_path))
    missing = [f for f in ("total_kwh", "total_amount") if bill.get(f) is None]
    if missing:
        await update.message.reply_text(
            "I couldn't read these fields from the PDF: "
            + ", ".join(missing)
            + ".\nIt may be a scanned image. You can set them manually later."
        )
        return
    STORE.set_bill(bill)
    await update.message.reply_text(
        f"📄 Bill read: RM {bill['total_amount']} for {bill['total_kwh']} kWh "
        f"({bill.get('billing_period_start')} → {bill.get('billing_period_end')})."
    )


def _current_split():
    """Build the split from cycle state. Returns (split_doc, error_str)."""
    cycle = STORE.cycle()
    if not cycle.get("open"):
        return None, "No open cycle. Use /newbill."
    bill = cycle.get("bill")
    if not bill:
        return None, "No bill yet — forward me the TNB PDF."
    missing = STORE.missing_rooms()
    if missing:
        return None, "Missing readings for: " + ", ".join(missing)

    current = {room: cycle["readings"][room]["kwh"] for room in CONFIG["rooms"]}
    previous = read_previous_readings(dict(CONFIG["ledger"]))
    people = STORE.people_map()
    split = compute_split(bill["total_amount"], bill["total_kwh"], current, previous, people)

    split_doc = {
        "billing_period_start": bill.get("billing_period_start"),
        "billing_period_end": bill.get("billing_period_end"),
        "total_amount": bill["total_amount"],
        "total_kwh": bill["total_kwh"],
        "split": split["split"],
        "_rate": split["rate"],
        "_hf_part": split["hf_part"],
        "_current_readings": current,
    }
    return split_doc, None


async def cmd_setpeople(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    # Usage: /setpeople Big Room 3   (room may contain spaces; last token is count)
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /setpeople <Room Name> <count>")
        return
    count = context.args[-1]
    room = " ".join(context.args[:-1])
    if room not in CONFIG["rooms"]:
        await update.message.reply_text(f"Unknown room '{room}'. Rooms: {', '.join(CONFIG['rooms'])}")
        return
    STORE.set_people_override(room, int(count))
    await update.message.reply_text(f"Set {room} headcount to {count} for this cycle.")


async def cmd_preview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    split_doc, err = _current_split()
    if err:
        await update.message.reply_text("⚠️ " + err)
        return
    msgs = generate_messages(split_doc, CONFIG)
    lines = [
        f"*Preview* — rate RM {split_doc['_rate']:.4f}/kWh, "
        f"house-fund electricity part RM {split_doc['_hf_part']:.2f}",
        "",
    ]
    for m in msgs:
        recipients = [u["name"] for u in STORE.users_in_room(m["room"])]
        count, source = STORE.headcount(m["room"])
        lines.append(f"*{m['room']}* — {count} people ({source}); will DM: "
                     f"{', '.join(recipients) or '⚠️ nobody registered'}")
        lines.append(m["text"])
        lines.append("")
    lines.append("If correct, run /send.")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    split_doc, err = _current_split()
    if err:
        await update.message.reply_text("⚠️ " + err)
        return
    msgs = {m["room"]: m for m in generate_messages(split_doc, CONFIG)}
    qr_path = CONFIG["messaging"]["qr_image_path"]
    sent, failed = [], []
    for room in CONFIG["rooms"]:
        text = msgs[room]["text"]
        for user in STORE.users_in_room(room):
            try:
                with open(qr_path, "rb") as photo:
                    await context.bot.send_photo(chat_id=user["id"], photo=photo, caption=text)
                sent.append(user["name"])
            except Exception as e:  # never aborts the rest of the run
                log.warning("send to %s failed: %s", user["name"], e)
                failed.append(f"{user['name']} ({room})")

    # Persist to the Excel ledger and close the cycle.
    split_for_ledger = {"rate": split_doc["_rate"], "hf_part": split_doc["_hf_part"], "split": split_doc["split"]}
    append_cycle(
        dict(CONFIG["ledger"]),
        readings=split_doc["_current_readings"],
        total_kwh=split_doc["total_kwh"],
        bill_amount=split_doc["total_amount"],
        split=split_for_ledger,
        when=date.today(),
    )
    STORE.close_cycle()

    report = [f"✅ Sent to {len(sent)} people; ledger updated; cycle closed."]
    if failed:
        report.append("⚠️ Could not reach (ask them to /start): " + ", ".join(failed))
    await update.message.reply_text("\n".join(report))


def _public_command_list():
    cmds = [BotCommand("start", "Register which room you live in")]
    for cmd, room in CONFIG.get("room_commands", {}).items():
        cmds.append(BotCommand(cmd, f"Submit {room} meter reading"))
    cmds.append(BotCommand("reading", "Submit your own room's reading"))
    return cmds


def _admin_command_list():
    return _public_command_list() + [
        BotCommand("newbill", "Open a new billing cycle"),
        BotCommand("setreading", "Set any room's reading"),
        BotCommand("setpeople", "Set a room's headcount"),
        BotCommand("status", "Show who has submitted"),
        BotCommand("people", "List registered people"),
        BotCommand("removeuser", "Remove a roommate"),
        BotCommand("admins", "List / manage admins"),
        BotCommand("preview", "Preview everyone's amount"),
        BotCommand("send", "Send results to everyone"),
    ]


async def _refresh_commands_for(context, uid):
    """Re-scope a single user's "/" menu after their admin role changes."""
    try:
        menu = _admin_command_list() if STORE.is_admin(uid) else _public_command_list()
        await context.bot.set_my_commands(menu, scope=BotCommandScopeChat(chat_id=uid))
    except Exception as e:  # non-fatal — menu is a convenience
        log.warning("Could not refresh command menu for %s: %s", uid, e)


async def _post_init(app):
    """Populate the Telegram "/" command menu (dropdown).

    Everyone sees the registration + reading commands; admins additionally see
    the management commands (scoped to each admin's private chat).
    """
    await app.bot.set_my_commands(_public_command_list())
    for admin_id in STORE.list_admins():
        try:
            await app.bot.set_my_commands(_admin_command_list(), scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception as e:  # non-fatal — menu is a convenience
            log.warning("Could not set admin command menu for %s: %s", admin_id, e)


async def cmd_people(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    users = STORE.all_users()
    admins = set(STORE.list_admins())
    if not users:
        await update.message.reply_text("No one is registered yet.")
        return
    lines = ["*Registered people*"]
    for room in CONFIG["rooms"]:
        lines.append(f"*{room}*:")
        members = [u for u in users if u["room"] == room]
        for u in members:
            tag = " 👑admin" if u["id"] in admins else ""
            lines.append(f"  • {u['name']} (id {u['id']}){tag}")
        if not members:
            lines.append("  (nobody)")
    unreg = [a for a in admins if a not in {u["id"] for u in users}]
    if unreg:
        lines.append("Admins not registered to a room: " + ", ".join(str(a) for a in unreg))
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_removeuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /removeuser <name or id>  (see /people)")
        return
    target = " ".join(context.args)
    removed, status = STORE.remove_user(target)
    if status == "removed":
        await update.message.reply_text(
            f"🗑 Removed {removed['name']} (id {removed['id']}) from {removed['room']}."
        )
    elif status == "ambiguous":
        await update.message.reply_text(
            f"More than one person matches '{target}'. Use their numeric id (see /people)."
        )
    else:
        await update.message.reply_text(f"No registered user matches '{target}'. See /people.")


async def cmd_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    name_by_id = {u["id"]: u["name"] for u in STORE.all_users()}
    lines = ["*Admins*"]
    for a in STORE.list_admins():
        lines.append(f"  • {name_by_id.get(a, '(not registered)')} — id {a}")
    lines.append("\nAdd: `/addadmin <id>`  •  Remove: `/removeadmin <id>`  •  Step down: `/stepdown`")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text(
            "Usage: /addadmin <numeric id>  (they get their id from @userinfobot)"
        )
        return
    try:
        uid = int(context.args[0])
    except ValueError:
        await update.message.reply_text("That's not a numeric id. Ask them to message @userinfobot.")
        return
    added = STORE.add_admin(uid)
    await _refresh_commands_for(context, uid)
    await update.message.reply_text(
        f"✅ {uid} is now an admin." if added else f"{uid} is already an admin."
    )


async def _do_remove_admin(update, context, uid):
    ok, reason = STORE.remove_admin(uid)
    if ok:
        await _refresh_commands_for(context, uid)
        who = "You are" if uid == update.effective_user.id else f"{uid} is"
        await update.message.reply_text(f"✅ {who} now a normal user (admin removed).")
    elif reason == "last admin":
        await update.message.reply_text(
            "⚠️ Can't remove the last admin — add another with /addadmin first."
        )
    else:
        await update.message.reply_text(f"{uid} is not an admin.")


async def cmd_removeadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /removeadmin <id>  (or /stepdown to remove yourself)")
        return
    arg = context.args[0]
    if arg.lower() == "me":
        uid = update.effective_user.id
    else:
        try:
            uid = int(arg)
        except ValueError:
            await update.message.reply_text("That's not a numeric id (or 'me').")
            return
    await _do_remove_admin(update, context, uid)


async def cmd_stepdown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await _do_remove_admin(update, context, update.effective_user.id)


def build_application():
    load_dotenv()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = Application.builder().token(token).post_init(_post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_room_chosen, pattern=r"^room:"))
    app.add_handler(CommandHandler("newbill", cmd_newbill))
    app.add_handler(CommandHandler("reading", cmd_reading))
    app.add_handler(CommandHandler("setreading", cmd_setreading))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.Document.PDF, on_pdf))
    app.add_handler(CommandHandler("setpeople", cmd_setpeople))
    app.add_handler(CommandHandler("preview", cmd_preview))
    app.add_handler(CommandHandler("send", cmd_send))
    app.add_handler(CommandHandler("people", cmd_people))
    app.add_handler(CommandHandler("removeuser", cmd_removeuser))
    app.add_handler(CommandHandler("admins", cmd_admins))
    app.add_handler(CommandHandler("addadmin", cmd_addadmin))
    app.add_handler(CommandHandler("removeadmin", cmd_removeadmin))
    app.add_handler(CommandHandler("stepdown", cmd_stepdown))
    # Short per-room reading commands (open to everyone): /br, /sr1, /sr2, ...
    for cmd, room in CONFIG.get("room_commands", {}).items():
        app.add_handler(CommandHandler(cmd, _make_room_reading_handler(cmd, room)))
    return app


def main():
    app = build_application()
    log.info("Bill bot starting (long polling).")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
