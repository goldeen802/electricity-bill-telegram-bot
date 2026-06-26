"""Telegram bill bot — long-polling entry point.

Run: python bot.py   (or pythonw bot.py for hidden auto-start)
Roommates: /start -> pick room. Submit a reading with /reading <n> (your own
room) or the short per-room commands /br <n>, /sr1 <n>, /sr2 <n> (anyone).
Admin (DM): /newbill, forward the TNB PDF, /status, /headcount, /people, /preview, /send.
"""
import json
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from telegram import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeChatMember,
    ForceReply,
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
from chores_store import ChoresStore
from chores_bot import register_chores, enroll_on_start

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

CHORES_CFG = CONFIG.get("chores", {})
CHORES_STORE = ChoresStore(
    path=Path(CHORES_CFG.get("data_path", "data/chores.json")),
    weights=CHORES_CFG.get("weights"),
)


def is_admin(user_id):
    return STORE.is_admin(user_id)


def _room_buttons():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(room, callback_data=f"room:{room}")] for room in CONFIG["rooms"]]
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat

    # In a group: Telegram forbids the bot from DMing someone until they have
    # opened it privately. So send a one-tap link into the private chat, where
    # the real setup (room pick) happens.
    if chat.type in ("group", "supergroup"):
        username = context.bot.username or (await context.bot.get_me()).username
        url = f"https://t.me/{username}?start=setup"
        await update.message.reply_text(
            f"👋 Hi {update.effective_user.first_name}! To get your electricity bill, "
            "set me up once in a private chat (Telegram won't let me message you "
            "until you do).\n\n"
            "*Two quick steps:*\n"
            "1️⃣ Tap the button below and press *Start*.\n"
            "2️⃣ Pick your room.\n\n"
            "That's it — after that you'll get your share here automatically.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("👉 Tap here to set up", url=url)]]
            ),
            parse_mode="Markdown",
        )
        return

    # In a private chat: delivery is already unlocked — register the room.
    await update.message.reply_text(
        "Welcome! 🏠 Tap the room you live in. After that you're all set — I'll "
        "send your share here each month.",
        reply_markup=_room_buttons(),
    )


async def on_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Greet people who join the group and hand them a one-tap setup link.

    Telegram won't let the bot DM someone until they've opened it privately, and
    it can't auto-run /start for them — so the button deep-links into the private
    chat where a single tap on Telegram's START button kicks off registration.
    """
    members = update.message.new_chat_members if update.message else []
    # Greet only real new humans — skip the bot itself being added to the group.
    new_people = [m for m in members if not m.is_bot]
    if not new_people:
        return

    username = context.bot.username or (await context.bot.get_me()).username
    url = f"https://t.me/{username}?start=setup"
    names = ", ".join(m.first_name for m in new_people)
    await update.message.reply_text(
        f"👋 Welcome {names}! I'm the electricity bill bot — I'll send you your "
        "monthly share automatically.\n\n"
        "Telegram won't let me message you until you open me once, so:\n"
        "1️⃣ Tap the button below and press *Start*.\n"
        "2️⃣ Pick your room.\n\n"
        "That's all — after that your bill arrives in your private chat each month.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("👉 Tap here to set up", url=url)]]
        ),
        parse_mode="Markdown",
    )


async def on_left_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Auto-clean a registration when its owner leaves the group.

    Their reading commands and bill DMs would otherwise keep counting a person
    who's gone. We drop the room registration; admin status is left untouched so
    an admin who steps out (or is briefly removed) can't accidentally lock the
    house out — admins are still managed explicitly via /people.
    """
    left = update.message.left_chat_member if update.message else None
    if not left or left.is_bot:
        return
    room = STORE.room_of(left.id)
    removed, status = STORE.remove_user(left.id)
    CHORES_STORE.on_leave(left.id)
    if status == "removed":
        log.info("Auto-removed %s (left group) from room %s", left.full_name, room)


async def on_room_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    room = query.data.split(":", 1)[1]
    user = query.from_user
    STORE.register(user.id, user.full_name, room)
    enroll_on_start(CHORES_STORE, user.id, user.full_name)
    await query.edit_message_text(
        f"✅ All set, {user.full_name} — you're registered to *{room}*.\n\n"
        "Each month, submit your meter reading in the group with /br, /sr1 or "
        "/sr2 (tap it, then type the number). I'll send your bill right here. 👍",
        parse_mode="Markdown",
    )


def _announcement_text():
    cmd_lines = "\n".join(
        f"• {room} → /{cmd}" for cmd, room in CONFIG.get("room_commands", {}).items()
    )
    return (
        "📢 New electricity bill is open!\n"
        "Submit your room's current meter reading:\n"
        f"{cmd_lines}\n\n"
        "Tap the command, then type the number. New here? Send /start."
    )


async def cmd_newbill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    # Keep a bill ONLY if it belongs to a still-open cycle (i.e. a PDF forwarded
    # this session before /newbill). A bill left over from a finished/closed
    # month is NOT carried over.
    cur = STORE.cycle()
    keep = bool(cur.get("open") and cur.get("bill"))
    STORE.open_cycle(keep_bill=keep)
    pdf_hint = (
        "📄 Cycle opened. Forward the TNB bill PDF to me HERE in this private "
        "chat when ready — a PDF sent in the group can't reach me (Telegram "
        "hides group messages from bots)."
    )
    gid = _group_id()
    if gid:
        await context.bot.send_message(chat_id=gid, text=_announcement_text())
        # Privately remind the admin who triggered it where the PDF must go.
        try:
            await context.bot.send_message(chat_id=update.effective_user.id, text=pdf_hint)
        except Exception:  # admin hasn't opened a DM with the bot
            if update.effective_chat.id != gid:
                await update.message.reply_text("✅ New cycle opened — announced in the group.")
    else:
        await update.message.reply_text(_announcement_text() + "\n\n" + pdf_hint)


async def cmd_chatid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin helper: report the current chat's numeric id (for group setup)."""
    if not is_admin(update.effective_user.id):
        return
    chat = update.effective_chat
    await update.message.reply_text(
        f"This chat's id is: `{chat.id}`\n"
        "If this is your bill group, copy it into config.json as "
        "`telegram.group_chat_id`, then restart the bot.",
        parse_mode="Markdown",
    )


# Marker placed in every reading prompt so the reply handler can recognise its
# own ForceReply prompts (and read the room name back out of them).
READING_PROMPT_TAG = "🔢"


def _reading_prompt_text(room):
    return f"{READING_PROMPT_TAG} Reply with {room}'s meter reading — just the number (e.g. 3448.1):"


async def _ask_for_reading(update, room):
    """Open the user's keyboard focused on a reply box that wants the number."""
    await update.message.reply_text(
        _reading_prompt_text(room), reply_markup=ForceReply(selective=True)
    )


def _record_reading(room, value, by):
    STORE.record_reading(room, value, by)


async def cmd_reading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    room = STORE.room_of(user.id)
    if room is None:
        await update.message.reply_text(
            "I don't know your room yet. DM me /start first to register."
        )
        return
    if not STORE.cycle().get("open"):
        await update.message.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
        return
    if not context.args:
        await _ask_for_reading(update, room)  # tapped from menu / no number given
        return
    try:
        value = float(context.args[0])
    except ValueError:
        await update.message.reply_text("That doesn't look like a number. Example: /reading 3448.1")
        return
    _record_reading(room, value, user.full_name)
    await update.message.reply_text(f"✅ {room}: {value} kWh recorded ({user.full_name}).")


def _extract_room_readings(text):
    """Find every '/cmd <number>' in a message and map to (room, value).

    Lets one message set several rooms at once, e.g. '/br 3687, /sr1 1779'.
    Tolerates an @botname suffix (groups) and assorted separators.
    """
    found = []
    for cmd, room in CONFIG.get("room_commands", {}).items():
        m = re.search(
            r"/" + re.escape(cmd) + r"(?:@\w+)?[\s:=,-]*(\d+(?:\.\d+)?)",
            text or "",
            re.IGNORECASE,
        )
        if m:
            found.append((room, float(m.group(1))))
    return found


def _make_room_reading_handler(cmd, room):
    """Build an open-to-everyone handler for a short per-room command (/br, /sr1...).
    The handler parses the WHOLE message, so several rooms can be set in one text."""
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not STORE.cycle().get("open"):
            await update.message.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
            return
        found = _extract_room_readings(update.message.text)
        if not found:
            await _ask_for_reading(update, room)  # tapped from the "/" menu, no number
            return
        by = update.effective_user.full_name
        lines = []
        for rm, value in found:
            _record_reading(rm, value, by)
            lines.append(f"✅ {rm}: {value:g} kWh")
        await update.message.reply_text("\n".join(lines) + f"\n(recorded by {by})")

    return handler


async def on_reading_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Capture the number a user types in reply to a ForceReply reading prompt."""
    msg = update.message
    replied = msg.reply_to_message
    if not replied or not replied.from_user or not replied.from_user.is_bot:
        return
    if READING_PROMPT_TAG not in (replied.text or ""):
        return
    room = next((r for r in CONFIG["rooms"] if r in replied.text), None)
    if room is None:
        return
    if not STORE.cycle().get("open"):
        await msg.reply_text("No billing cycle is open yet — ask the admin to /newbill.")
        return
    try:
        value = float((msg.text or "").strip())
    except ValueError:
        await msg.reply_text("Please reply with just a number, e.g. 3448.1")
        return
    by = update.effective_user.full_name
    _record_reading(room, value, by)
    await msg.reply_text(f"✅ {room}: {value} kWh recorded ({by}).")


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
    # PDF can be forwarded before /newbill — open a cycle for it if none is open.
    if not STORE.cycle().get("open"):
        STORE.open_cycle()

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


def _resolve_room(token):
    """Match a room by its short command key (br/sr1/sr2, any case) or full name."""
    t = (token or "").strip().lower()
    for cmd, room in CONFIG.get("room_commands", {}).items():
        if t == cmd.lower():
            return room
    for room in CONFIG["rooms"]:
        if t == room.lower():
            return room
    return None


async def cmd_headcount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin: set how many people a room's charge is split between, this cycle.

    Accepts the short key or the full name: /headcount sr1 3  or  /headcount Small Room 3
    """
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /headcount sr1 3   (or: /headcount Small Room 3)")
        return
    count = context.args[-1]
    room = _resolve_room(" ".join(context.args[:-1]))
    if room is None:
        keys = ", ".join(CONFIG.get("room_commands", {}).keys())
        await update.message.reply_text(f"Unknown room. Use one of: {keys} (or the full room name).")
        return
    if not count.isdigit():
        await update.message.reply_text("The number of people must be a whole number, e.g. /headcount sr1 3")
        return
    STORE.set_people_override(room, int(count))
    await update.message.reply_text(f"✅ {room} will be split between {count} people this cycle.")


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
    cmds = [BotCommand("start", "🧾 Register your room (+ enrolls you in chores)")]
    cmds.append(BotCommand("reading", "🧾 Submit your room's meter reading"))
    for cmd, room in CONFIG.get("room_commands", {}).items():
        cmds.append(BotCommand(cmd, f"🧾 Submit {room} meter reading"))
    cmds.append(BotCommand("chores", "🧽 This week's chores & who's done"))
    cmds.append(BotCommand("help", "ℹ️ Show all commands by section"))
    return cmds


def _admin_command_list():
    return _public_command_list() + [
        BotCommand("newbill", "🛠 Open a billing cycle"),
        BotCommand("status", "🛠 Who has submitted readings"),
        BotCommand("preview", "🛠 Preview everyone's amount"),
        BotCommand("send", "🛠 Send bill results"),
        BotCommand("headcount", "🛠 Set a room's headcount"),
        BotCommand("people", "🛠 Manage people & admins"),
        BotCommand("groups", "🛠 Manage chore groups"),
        BotCommand("chores_points", "🛠 Chore fairness audit"),
    ]


def _group_id():
    gid = CONFIG.get("telegram", {}).get("group_chat_id")
    return gid or None


async def _apply_admin_menu(bot, uid):
    """Set a user's "/" menu (admin or public, per their current status) in BOTH
    their private chat and — if a group is configured — within the group, so an
    admin sees the management commands in the group dropdown too."""
    menu = _admin_command_list() if STORE.is_admin(uid) else _public_command_list()
    try:
        await bot.set_my_commands(menu, scope=BotCommandScopeChat(chat_id=uid))
    except Exception as e:  # non-fatal — menu is a convenience
        log.warning("DM menu for %s: %s", uid, e)
    gid = _group_id()
    if gid:
        try:
            await bot.set_my_commands(
                menu, scope=BotCommandScopeChatMember(chat_id=gid, user_id=uid)
            )
        except Exception as e:  # non-fatal — e.g. user not in the group yet
            log.warning("Group menu for %s: %s", uid, e)


async def _refresh_commands_for(context, uid):
    """Re-scope a single user's "/" menu after their admin role changes."""
    await _apply_admin_menu(context.bot, uid)


async def _post_init(app):
    """Populate the Telegram "/" command menu (dropdown).

    Everyone sees the registration + reading commands; admins additionally see
    the management commands in their DM and (if set) inside the group.
    """
    await app.bot.set_my_commands(_public_command_list())
    for admin_id in STORE.list_admins():
        await _apply_admin_menu(app.bot, admin_id)


def _people_view():
    """Build the /people message text + inline keyboard (one row per person:
    a toggle-admin button and a remove button)."""
    def _room_rank(u):
        return CONFIG["rooms"].index(u["room"]) if u["room"] in CONFIG["rooms"] else 99

    users = sorted(STORE.all_users(), key=lambda u: (_room_rank(u), u["name"].lower()))
    admins = set(STORE.list_admins())

    lines = ["*People* — tap a button below to manage"]
    for room in CONFIG["rooms"]:
        members = [u for u in users if u["room"] == room]
        names = ", ".join(f"{u['name']}{' 👑' if u['id'] in admins else ''}" for u in members)
        lines.append(f"*{room}*: {names or '(nobody)'}")
    orphans = [a for a in admins if a not in {u['id'] for u in users}]
    if orphans:
        lines.append("Admins not in a room: " + ", ".join(str(a) for a in orphans))
    if not users:
        lines.append("\n(nobody has registered yet)")

    rows = []
    for u in users:
        is_adm = u["id"] in admins
        toggle = InlineKeyboardButton(
            ("⬇️ Unadmin " if is_adm else "👑 Admin ") + u["name"],
            callback_data=f"padm:{u['id']}",
        )
        remove = InlineKeyboardButton("🗑 " + u["name"], callback_data=f"pdel:{u['id']}")
        rows.append([toggle, remove])
    markup = InlineKeyboardMarkup(rows) if rows else None
    return "\n".join(lines), markup


async def cmd_people(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    text, markup = _people_view()
    await update.message.reply_text(text, reply_markup=markup, parse_mode="Markdown")


async def on_people_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /people inline buttons: toggle admin (padm:<id>) or remove user (pdel:<id>)."""
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("Admins only.", show_alert=True)
        return
    action, _, raw = query.data.partition(":")
    uid = int(raw)

    if action == "padm":
        if STORE.is_admin(uid):
            ok, reason = STORE.remove_admin(uid)
            if not ok and reason == "last admin":
                await query.answer("Can't remove the last admin.", show_alert=True)
                return
            note = "Removed admin"
        else:
            STORE.add_admin(uid)
            note = "Made admin"
        await _refresh_commands_for(context, uid)
    elif action == "pdel":
        # Removing a person removes them fully (registration + admin). Guard the
        # last admin so you can't lock everyone out by deleting yourself.
        if STORE.is_admin(uid):
            ok, reason = STORE.remove_admin(uid)
            if not ok and reason == "last admin":
                await query.answer("Can't remove the last admin.", show_alert=True)
                return
            await _refresh_commands_for(context, uid)
        removed, status = STORE.remove_user(uid)
        note = f"Removed {removed['name']}" if status == "removed" else "Removed admin"
    else:
        note = ""

    await query.answer(note)
    text, markup = _people_view()
    try:
        await query.edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
    except Exception:
        pass  # e.g. "message is not modified" — harmless


def build_application():
    load_dotenv()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = Application.builder().token(token).post_init(_post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, on_new_member))
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, on_left_member))
    app.add_handler(CallbackQueryHandler(on_room_chosen, pattern=r"^room:"))
    app.add_handler(CommandHandler("newbill", cmd_newbill))
    app.add_handler(CommandHandler("chatid", cmd_chatid))
    app.add_handler(CommandHandler("reading", cmd_reading))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.Document.PDF, on_pdf))
    app.add_handler(MessageHandler(filters.REPLY & filters.TEXT & ~filters.COMMAND, on_reading_reply))
    app.add_handler(CommandHandler("headcount", cmd_headcount))
    app.add_handler(CommandHandler("preview", cmd_preview))
    app.add_handler(CommandHandler("send", cmd_send))
    app.add_handler(CommandHandler("people", cmd_people))
    app.add_handler(CallbackQueryHandler(on_people_action, pattern=r"^p(adm|del):"))
    # Short per-room reading commands (open to everyone): /br, /sr1, /sr2, ...
    for cmd, room in CONFIG.get("room_commands", {}).items():
        app.add_handler(CommandHandler(cmd, _make_room_reading_handler(cmd, room)))

    # One-time: enroll already-registered roommates into balanced chore groups.
    existing = [str(u["id"]) for u in STORE.all_users()]
    if existing and all(CHORES_STORE.group_of(u) is None for u in existing):
        CHORES_STORE.backfill(existing)

    register_chores(
        app, CHORES_STORE,
        group_chat_id=_group_id(),
        is_admin=is_admin,
        tz=CHORES_CFG.get("timezone", "Asia/Kuala_Lumpur"),
    )
    return app


def main():
    app = build_application()
    log.info("Bill bot starting (long polling).")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
