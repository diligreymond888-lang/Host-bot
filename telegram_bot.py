"""
Main Telegram Bot - Hosting Platform Bot
Handles user interactions for bot hosting, file management
"""
import os
import json
import logging
import asyncio
import re
from datetime import datetime
from typing import Optional
import humanize
import requests

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ConversationHandler, filters, ContextTypes
)
from telegram.constants import ParseMode

from storage_manager import (
    get_user, save_user, get_all_users,
    save_bot, get_bot, get_user_bots, delete_bot,
    save_file_record, get_file, get_user_files, delete_file,
    add_bot_log, get_bot_logs, get_global_stats,
    set_admin, init_storage
)
from bot_manager import (
    validate_bot_token, start_bot, stop_bot,
    restart_bot, get_bot_status, get_all_statuses
)

logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8779579899:AAFs0SiNnt_gzInrbxP5wQB49mLmBKoD520")
API_ID = int(os.environ.get("API_ID", "31802482"))
API_HASH = os.environ.get("API_HASH", "184c16c584a0e350a252271029cf7eb7")
WEB_PANEL_URL = os.environ.get("WEB_PANEL_URL", "")

# Conversation states
(
    WAITING_BOT_TOKEN, WAITING_BOT_NAME, WAITING_BOT_CODE,
    WAITING_FILE_NAME, CONFIRMING_DELETE
) = range(5)

# Admin IDs (set via /setadmin command or env)
ADMIN_IDS = set(map(int, filter(None, os.environ.get("ADMIN_IDS", "").split(","))))


def is_admin(user_id: int) -> bool:
    user = get_user(user_id)
    return user.get("is_admin", False) or user_id in ADMIN_IDS


def format_size(bytes_val: int) -> str:
    return humanize.naturalsize(bytes_val, binary=True)


def main_keyboard():
    return ReplyKeyboardMarkup([
        ["🤖 My Bots", "📁 My Files"],
        ["➕ Add Bot", "📤 Upload File"],
        ["📊 Status", "⚙️ Settings"],
        ["🌐 Web Panel", "ℹ️ Help"],
    ], resize_keyboard=True)


# ─── COMMANDS ────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db_user = get_user(user.id)
    db_user["username"] = user.username
    db_user["first_name"] = user.first_name
    save_user(db_user)

    panel_url = WEB_PANEL_URL or "Not configured"
    await update.message.reply_text(
        f"🚀 *Welcome to Telegram Bot Hosting!*\n\n"
        f"Hello, {user.first_name}!\n\n"
        f"I can help you:\n"
        f"• 🤖 Host & manage Telegram bots\n"
        f"• 📁 Upload & share files\n"
        f"• 📊 Monitor bot status & logs\n"
        f"• 🌐 Access web control panel\n\n"
        f"🌐 Web Panel: {panel_url}\n\n"
        f"Use the menu below to get started!",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_keyboard()
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 *Help & Commands*\n\n"
        "*Bot Management:*\n"
        "/addbottoken `<token>` — Add a new bot by token\n"
        "/mybots — List your hosted bots\n"
        "/startbot `<bot_id>` — Start a bot\n"
        "/stopbot `<bot_id>` — Stop a bot\n"
        "/restartbot `<bot_id>` — Restart a bot\n"
        "/botstatus `<bot_id>` — Get bot status\n"
        "/botlogs `<bot_id>` — View bot logs\n"
        "/deletebot `<bot_id>` — Delete a bot\n\n"
        "*File Management:*\n"
        "/myfiles — List your files\n"
        "/deletefile `<file_id>` — Delete a file\n"
        "Send any file — Upload it to the platform\n\n"
        "*General:*\n"
        "/status — Platform status\n"
        "/panel — Web panel link\n"
        "/help — Show this message\n\n"
        "*Admin Only:*\n"
        "/stats — Global statistics\n"
        "/allusers — List all users\n"
        "/setadmin `<user_id>` — Set admin\n"
        "/broadcast `<message>` — Broadcast to all users",
        parse_mode=ParseMode.MARKDOWN
    )


async def cmd_mybots(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bots = get_user_bots(user_id)

    if not bots:
        await update.message.reply_text(
            "🤖 You have no hosted bots yet.\n\n"
            "Use ➕ *Add Bot* or /addbottoken to add your first bot!",
            parse_mode=ParseMode.MARKDOWN
        )
        return

    msg = f"🤖 *Your Hosted Bots* ({len(bots)})\n\n"
    for bot in bots:
        status = get_bot_status(bot["bot_id"])
        emoji = "🟢" if status["is_running"] else "🔴"
        msg += (
            f"{emoji} *{bot.get('name', 'Unnamed')}*\n"
            f"   ID: `{bot['bot_id'][:8]}...`\n"
            f"   Status: {status['status']}\n"
            f"   Added: {bot.get('created_at', 'N/A')[:10]}\n\n"
        )

    keyboard = []
    for bot in bots:
        bid = bot["bot_id"]
        keyboard.append([
            InlineKeyboardButton(f"⚙️ {bot.get('name', bid[:8])}", callback_data=f"botmenu:{bid}")
        ])

    await update.message.reply_text(
        msg,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def cmd_addbottoken(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text(
            "📝 *Add Bot by Token*\n\n"
            "Usage: /addbottoken `<your_bot_token>`\n\n"
            "Example:\n`/addbottoken 1234567890:ABCdefGHIjklMNOpqrSTUvwxyz`",
            parse_mode=ParseMode.MARKDOWN
        )
        return

    token = args[0].strip()
    user_id = update.effective_user.id
    existing_bots = get_user_bots(user_id)

    if len(existing_bots) >= 5:
        await update.message.reply_text("❌ You have reached the maximum of 5 hosted bots.")
        return

    msg = await update.message.reply_text("🔍 Validating bot token...")

    bot_info = validate_bot_token(token)
    if not bot_info:
        await msg.edit_text("❌ Invalid bot token. Please check and try again.")
        return

    bot_name = f"@{bot_info['username']}"
    bot_id_tg = bot_info["id"]

    # Check duplicate
    for b in existing_bots:
        if b.get("telegram_id") == bot_id_tg:
            await msg.edit_text(f"⚠️ Bot {bot_name} is already in your list!")
            return

    bot_data = {
        "name": bot_name,
        "token": token,
        "telegram_id": bot_id_tg,
        "username": bot_info["username"],
        "first_name": bot_info["first_name"],
        "script_type": "echo",
        "status": "stopped",
    }

    saved_id = save_bot(user_id, bot_data)

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("▶️ Start Bot", callback_data=f"start:{saved_id}"),
            InlineKeyboardButton("⚙️ Manage", callback_data=f"botmenu:{saved_id}"),
        ]
    ])

    await msg.edit_text(
        f"✅ *Bot Added Successfully!*\n\n"
        f"🤖 Bot: {bot_name}\n"
        f"📛 Name: {bot_info['first_name']}\n"
        f"🆔 Hosting ID: `{saved_id[:8]}...`\n\n"
        f"Use the buttons below to start your bot!",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )


async def cmd_startbot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /startbot <bot_id>")
        return
    bot_id = context.args[0]
    bot = get_bot(bot_id)
    if not bot or bot.get("owner_id") != update.effective_user.id:
        await update.message.reply_text("❌ Bot not found or not yours.")
        return
    msg = await update.message.reply_text("⏳ Starting bot...")
    success = start_bot(bot_id)
    if success:
        await msg.edit_text(f"✅ Bot *{bot.get('name')}* started!", parse_mode=ParseMode.MARKDOWN)
    else:
        await msg.edit_text("❌ Failed to start bot. Check logs.")


async def cmd_stopbot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /stopbot <bot_id>")
        return
    bot_id = context.args[0]
    bot = get_bot(bot_id)
    if not bot or bot.get("owner_id") != update.effective_user.id:
        await update.message.reply_text("❌ Bot not found or not yours.")
        return
    msg = await update.message.reply_text("⏳ Stopping bot...")
    success = stop_bot(bot_id)
    if success:
        await msg.edit_text(f"⛔ Bot *{bot.get('name')}* stopped.", parse_mode=ParseMode.MARKDOWN)
    else:
        await msg.edit_text("❌ Failed to stop bot.")


async def cmd_restartbot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /restartbot <bot_id>")
        return
    bot_id = context.args[0]
    bot = get_bot(bot_id)
    if not bot or bot.get("owner_id") != update.effective_user.id:
        await update.message.reply_text("❌ Bot not found or not yours.")
        return
    msg = await update.message.reply_text("🔄 Restarting bot...")
    success = restart_bot(bot_id)
    if success:
        await msg.edit_text(f"✅ Bot *{bot.get('name')}* restarted!", parse_mode=ParseMode.MARKDOWN)
    else:
        await msg.edit_text("❌ Failed to restart bot.")


async def cmd_botstatus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /botstatus <bot_id>")
        return
    bot_id = context.args[0]
    status = get_bot_status(bot_id)
    emoji = "🟢" if status["is_running"] else "🔴"
    await update.message.reply_text(
        f"{emoji} *Bot Status*\n\n"
        f"Name: {status.get('name', 'N/A')}\n"
        f"Status: `{status['status']}`\n"
        f"PID: `{status.get('pid', 'N/A')}`\n"
        f"Memory: `{status.get('memory_mb', 0)} MB`\n"
        f"CPU: `{status.get('cpu_percent', 0)}%`\n"
        f"Last Change: {status.get('last_status_change', 'N/A')}",
        parse_mode=ParseMode.MARKDOWN
    )


async def cmd_botlogs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /botlogs <bot_id>")
        return
    bot_id = context.args[0]
    bot = get_bot(bot_id)
    if not bot or bot.get("owner_id") != update.effective_user.id:
        await update.message.reply_text("❌ Bot not found or not yours.")
        return
    logs = get_bot_logs(bot_id, limit=30)
    if not logs:
        await update.message.reply_text("📋 No logs available yet.")
        return
    log_text = "\n".join(logs[-20:])
    await update.message.reply_text(
        f"📋 *Bot Logs* — {bot.get('name')}\n\n```\n{log_text[:3500]}\n```",
        parse_mode=ParseMode.MARKDOWN
    )


async def cmd_deletebot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /deletebot <bot_id>")
        return
    bot_id = context.args[0]
    user_id = update.effective_user.id
    bot = get_bot(bot_id)
    if not bot or bot.get("owner_id") != user_id:
        await update.message.reply_text("❌ Bot not found or not yours.")
        return

    stop_bot(bot_id)
    delete_bot(bot_id, user_id)
    await update.message.reply_text(f"🗑️ Bot *{bot.get('name')}* deleted.", parse_mode=ParseMode.MARKDOWN)


async def cmd_myfiles(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    files = get_user_files(user_id)

    if not files:
        await update.message.reply_text(
            "📁 You have no uploaded files yet.\n\n"
            "Send any file to upload it to the platform!"
        )
        return

    msg = f"📁 *Your Files* ({len(files)})\n\n"
    for f in files[:10]:
        size_str = format_size(f.get("file_size", 0))
        msg += (
            f"📄 *{f.get('file_name', 'Unknown')}*\n"
            f"   Size: {size_str} | Downloads: {f.get('download_count', 0)}\n"
            f"   ID: `{f['file_id'][:8]}`\n\n"
        )

    if len(files) > 10:
        msg += f"_...and {len(files) - 10} more files_\n"

    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    stats = get_global_stats()
    import psutil
    cpu = psutil.cpu_percent(interval=1)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    await update.message.reply_text(
        f"📊 *Platform Status*\n\n"
        f"👥 Users: `{stats['total_users']}`\n"
        f"🤖 Bots: `{stats['total_bots']}` ({stats['running_bots']} running)\n"
        f"📁 Files: `{stats['total_files']}`\n"
        f"💾 Storage: `{format_size(stats['total_storage_bytes'])}`\n"
        f"📥 Downloads: `{stats['total_downloads']}`\n\n"
        f"🖥️ *System Resources*\n"
        f"CPU: `{cpu}%`\n"
        f"RAM: `{mem.percent}%` ({format_size(mem.used)} / {format_size(mem.total)})\n"
        f"Disk: `{disk.percent}%` ({format_size(disk.used)} / {format_size(disk.total)})",
        parse_mode=ParseMode.MARKDOWN
    )


async def cmd_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = WEB_PANEL_URL or "Set WEB_PANEL_URL env variable"
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("🌐 Open Web Panel", url=url)
    ]]) if WEB_PANEL_URL else None
    await update.message.reply_text(
        f"🌐 *Web Control Panel*\n\n"
        f"URL: {url}\n\n"
        f"Access your full dashboard, manage bots,\n"
        f"view files and monitor the platform.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )


# ─── ADMIN COMMANDS ───────────────────────────────────────────────────────────

async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only.")
        return
    stats = get_global_stats()
    await update.message.reply_text(
        f"📊 *Global Statistics*\n\n"
        f"Users: {stats['total_users']}\n"
        f"Total Bots: {stats['total_bots']}\n"
        f"Running Bots: {stats['running_bots']}\n"
        f"Files: {stats['total_files']}\n"
        f"Storage: {format_size(stats['total_storage_bytes'])}\n"
        f"Downloads: {stats['total_downloads']}",
        parse_mode=ParseMode.MARKDOWN
    )


async def cmd_setadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /setadmin <user_id>")
        return
    try:
        target_id = int(context.args[0])
        set_admin(target_id, True)
        await update.message.reply_text(f"✅ User {target_id} is now an admin.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")


async def cmd_allusers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only.")
        return
    users = get_all_users()
    msg = f"👥 *All Users* ({len(users)})\n\n"
    for u in users[:20]:
        name = u.get("first_name", "Unknown")
        uname = f"@{u['username']}" if u.get("username") else "No username"
        admin_badge = "👑" if u.get("is_admin") else ""
        msg += f"{admin_badge} {name} ({uname}) — ID: `{u['id']}`\n"
    await update.message.reply_text(msg, parse_mode=ParseMode.MARKDOWN)


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /broadcast <message>")
        return
    message = " ".join(context.args)
    users = get_all_users()
    sent = 0
    for u in users:
        try:
            await context.bot.send_message(u["id"], f"📢 *Broadcast*\n\n{message}", parse_mode=ParseMode.MARKDOWN)
            sent += 1
        except Exception:
            pass
    await update.message.reply_text(f"✅ Broadcast sent to {sent}/{len(users)} users.")


# ─── FILE HANDLER ─────────────────────────────────────────────────────────────

async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle file uploads"""
    user_id = update.effective_user.id
    message = update.message

    tg_file = None
    file_name = "unknown"
    file_size = 0
    file_type = "file"

    if message.document:
        tg_file = message.document
        file_name = tg_file.file_name or "document"
        file_size = tg_file.file_size or 0
        file_type = "document"
    elif message.photo:
        tg_file = message.photo[-1]
        file_name = f"photo_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.jpg"
        file_size = tg_file.file_size or 0
        file_type = "photo"
    elif message.video:
        tg_file = message.video
        file_name = tg_file.file_name or f"video_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.mp4"
        file_size = tg_file.file_size or 0
        file_type = "video"
    elif message.audio:
        tg_file = message.audio
        file_name = tg_file.file_name or f"audio_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.mp3"
        file_size = tg_file.file_size or 0
        file_type = "audio"
    elif message.voice:
        tg_file = message.voice
        file_name = f"voice_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.ogg"
        file_size = tg_file.file_size or 0
        file_type = "voice"

    if not tg_file:
        return

    msg = await message.reply_text(f"📤 Uploading *{file_name}*...", parse_mode=ParseMode.MARKDOWN)

    file_info = {
        "file_name": file_name,
        "file_size": file_size,
        "file_type": file_type,
        "telegram_file_id": tg_file.file_id,
        "mime_type": getattr(tg_file, "mime_type", "application/octet-stream"),
    }

    file_id = save_file_record(user_id, file_info)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🗑️ Delete", callback_data=f"delfile:{file_id}")]
    ])

    await msg.edit_text(
        f"✅ *File Uploaded!*\n\n"
        f"📄 Name: `{file_name}`\n"
        f"📦 Size: {format_size(file_size)}\n"
        f"🆔 ID: `{file_id[:8]}`\n"
        f"🕐 Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC\n\n"
        f"Use /myfiles to see all your files.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=keyboard
    )


# ─── CALLBACK HANDLER ─────────────────────────────────────────────────────────

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id

    if data.startswith("botmenu:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if not bot:
            await query.edit_message_text("❌ Bot not found.")
            return
        status = get_bot_status(bot_id)
        emoji = "🟢" if status["is_running"] else "🔴"
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("▶️ Start", callback_data=f"start:{bot_id}"),
                InlineKeyboardButton("⏹️ Stop", callback_data=f"stop:{bot_id}"),
                InlineKeyboardButton("🔄 Restart", callback_data=f"restart:{bot_id}"),
            ],
            [
                InlineKeyboardButton("📋 Logs", callback_data=f"logs:{bot_id}"),
                InlineKeyboardButton("📊 Status", callback_data=f"status:{bot_id}"),
                InlineKeyboardButton("🗑️ Delete", callback_data=f"delbot:{bot_id}"),
            ],
            [InlineKeyboardButton("🔙 Back", callback_data="mybots")]
        ])
        await query.edit_message_text(
            f"{emoji} *Bot: {bot.get('name')}*\n\n"
            f"Status: `{status['status']}`\n"
            f"PID: `{status.get('pid', 'N/A')}`\n"
            f"Memory: `{status.get('memory_mb', 0)} MB`\n"
            f"CPU: `{status.get('cpu_percent', 0)}%`\n"
            f"ID: `{bot_id}`",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard
        )

    elif data.startswith("start:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            await query.edit_message_text("⏳ Starting bot...")
            success = start_bot(bot_id)
            result = "✅ Bot started!" if success else "❌ Failed to start bot."
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("⚙️ Manage", callback_data=f"botmenu:{bot_id}")
            ]])
            await query.edit_message_text(result, reply_markup=keyboard)

    elif data.startswith("stop:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            stop_bot(bot_id)
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("⚙️ Manage", callback_data=f"botmenu:{bot_id}")
            ]])
            await query.edit_message_text("⛔ Bot stopped.", reply_markup=keyboard)

    elif data.startswith("restart:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            await query.edit_message_text("🔄 Restarting bot...")
            restart_bot(bot_id)
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("⚙️ Manage", callback_data=f"botmenu:{bot_id}")
            ]])
            await query.edit_message_text("✅ Bot restarted!", reply_markup=keyboard)

    elif data.startswith("logs:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            logs = get_bot_logs(bot_id, 20)
            log_text = "\n".join(logs) if logs else "No logs yet."
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("🔙 Back", callback_data=f"botmenu:{bot_id}")
            ]])
            await query.edit_message_text(
                f"📋 *Logs: {bot.get('name')}*\n\n```\n{log_text[:3000]}\n```",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )

    elif data.startswith("status:"):
        bot_id = data.split(":")[1]
        status = get_bot_status(bot_id)
        emoji = "🟢" if status["is_running"] else "🔴"
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("🔙 Back", callback_data=f"botmenu:{bot_id}")
        ]])
        await query.edit_message_text(
            f"{emoji} *Status: {status.get('name')}*\n\n"
            f"Running: `{status['is_running']}`\n"
            f"Status: `{status['status']}`\n"
            f"PID: `{status.get('pid', 'N/A')}`\n"
            f"Memory: `{status.get('memory_mb', 0)} MB`\n"
            f"CPU: `{status.get('cpu_percent', 0)}%`",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard
        )

    elif data.startswith("delbot:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✅ Yes, Delete", callback_data=f"confirmdel:{bot_id}"),
                    InlineKeyboardButton("❌ Cancel", callback_data=f"botmenu:{bot_id}"),
                ]
            ])
            await query.edit_message_text(
                f"⚠️ *Delete Bot?*\n\nAre you sure you want to delete *{bot.get('name')}*?\nThis cannot be undone.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )

    elif data.startswith("confirmdel:"):
        bot_id = data.split(":")[1]
        bot = get_bot(bot_id)
        if bot and bot.get("owner_id") == user_id:
            stop_bot(bot_id)
            delete_bot(bot_id, user_id)
            await query.edit_message_text(f"🗑️ Bot *{bot.get('name')}* deleted.", parse_mode=ParseMode.MARKDOWN)

    elif data.startswith("delfile:"):
        file_id = data.split(":")[1]
        file_info = get_file(file_id)
        if file_info and file_info.get("owner_id") == user_id:
            delete_file(file_id, user_id)
            await query.edit_message_text("🗑️ File deleted.")

    elif data == "mybots":
        await cmd_mybots(update, context)


# ─── TEXT MENU HANDLER ────────────────────────────────────────────────────────

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    if text == "🤖 My Bots":
        await cmd_mybots(update, context)
    elif text == "📁 My Files":
        await cmd_myfiles(update, context)
    elif text == "➕ Add Bot":
        await update.message.reply_text(
            "🤖 *Add a Bot*\n\n"
            "To add a bot, use:\n"
            "`/addbottoken YOUR_BOT_TOKEN`\n\n"
            "Get a token from @BotFather on Telegram.",
            parse_mode=ParseMode.MARKDOWN
        )
    elif text == "📤 Upload File":
        await update.message.reply_text(
            "📤 *Upload a File*\n\n"
            "Simply send me any file, photo, video,\n"
            "or document and I'll store it for you!",
            parse_mode=ParseMode.MARKDOWN
        )
    elif text == "📊 Status":
        await cmd_status(update, context)
    elif text == "⚙️ Settings":
        user = get_user(update.effective_user.id)
        await update.message.reply_text(
            f"⚙️ *Your Account*\n\n"
            f"ID: `{user['id']}`\n"
            f"Bots: {len(user.get('bots', []))}/5\n"
            f"Files: {len(user.get('files', []))}\n"
            f"Storage: {format_size(user.get('storage_used_bytes', 0))}\n"
            f"Admin: {'Yes 👑' if user.get('is_admin') else 'No'}\n"
            f"Joined: {user.get('created_at', 'N/A')[:10]}",
            parse_mode=ParseMode.MARKDOWN
        )
    elif text == "🌐 Web Panel":
        await cmd_panel(update, context)
    elif text == "ℹ️ Help":
        await cmd_help(update, context)


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def run_bot():
    """Run the Telegram bot"""
    init_storage()

    app = Application.builder().token(BOT_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("mybots", cmd_mybots))
    app.add_handler(CommandHandler("addbottoken", cmd_addbottoken))
    app.add_handler(CommandHandler("startbot", cmd_startbot))
    app.add_handler(CommandHandler("stopbot", cmd_stopbot))
    app.add_handler(CommandHandler("restartbot", cmd_restartbot))
    app.add_handler(CommandHandler("botstatus", cmd_botstatus))
    app.add_handler(CommandHandler("botlogs", cmd_botlogs))
    app.add_handler(CommandHandler("deletebot", cmd_deletebot))
    app.add_handler(CommandHandler("myfiles", cmd_myfiles))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("panel", cmd_panel))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("setadmin", cmd_setadmin))
    app.add_handler(CommandHandler("allusers", cmd_allusers))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))

    # Callbacks
    app.add_handler(CallbackQueryHandler(handle_callback))

    # Files
    app.add_handler(MessageHandler(
        filters.Document.ALL | filters.PHOTO | filters.VIDEO | filters.AUDIO | filters.VOICE,
        handle_file
    ))

    # Text menu
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("🤖 Telegram Bot started!")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    run_bot()
