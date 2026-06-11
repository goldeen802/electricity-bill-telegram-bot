"""Telegram bill bot — long-polling entry point.

Run: python bot.py   (or pythonw bot.py for hidden auto-start)
Roommates: /start -> pick room -> /reading <number> in the group.
Admin (DM): /newbill, forward the TNB PDF, /status, /setpeople, /preview, /send.
"""
import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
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

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("billbot")

CONFIG = json.loads(Path("config.json").read_text(encoding="utf-8"))
STORE = Store(
    registry_path=Path("data/registry.json"),
    cycle_path=Path("data/cycle.json"),
    rooms=CONFIG["rooms"],
    room_people_default=CONFIG["room_people"],
)


def is_admin(user_id):
    return user_id == CONFIG["admin_user_id"]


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


def build_application():
    load_dotenv()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_room_chosen, pattern=r"^room:"))
    app.add_handler(CommandHandler("newbill", cmd_newbill))
    app.add_handler(CommandHandler("reading", cmd_reading))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.Document.PDF, on_pdf))
    return app


def main():
    app = build_application()
    log.info("Bill bot starting (long polling).")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
