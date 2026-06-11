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


def build_application():
    load_dotenv()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_room_chosen, pattern=r"^room:"))
    return app


def main():
    app = build_application()
    log.info("Bill bot starting (long polling).")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
