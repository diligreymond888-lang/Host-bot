"""
Bot Process Manager - Manages running hosted Telegram bots
Handles start, stop, restart, and monitoring of user bots
"""
import os
import sys
import json
import asyncio
import logging
import subprocess
import threading
import time
import signal
from datetime import datetime
from typing import Dict, Optional, List
import requests

from storage_manager import (
    get_bot, save_bot_direct, update_bot_status,
    add_bot_log, get_all_bots
)

logger = logging.getLogger(__name__)

# Track running bot processes
_running_processes: Dict[str, subprocess.Popen] = {}
_bot_threads: Dict[str, threading.Thread] = {}


def validate_bot_token(token: str) -> Optional[Dict]:
    """Validate a Telegram bot token via Bot API"""
    try:
        resp = requests.get(
            f"https://api.telegram.org/bot{token}/getMe",
            timeout=10
        )
        data = resp.json()
        if data.get("ok"):
            return data["result"]
        return None
    except Exception as e:
        logger.error(f"Token validation error: {e}")
        return None


def _create_bot_script(bot_data: Dict) -> str:
    """Generate a runnable bot script from user-provided code"""
    token = bot_data.get("token", "")
    script_type = bot_data.get("script_type", "echo")
    custom_code = bot_data.get("custom_code", "")

    if script_type == "custom" and custom_code:
        return custom_code

    # Default echo bot template
    return f'''
import logging
import os
import sys
import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = "{token}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Hello! I am a hosted bot.\\n"
        "I am running on the Telegram Hosting Platform.\\n\\n"
        "Commands:\\n"
        "/start - Show this message\\n"
        "/ping - Check if I am alive\\n"
        "/info - Bot information"
    )

async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🏓 Pong! I am alive and running.")

async def info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_info = await context.bot.get_me()
    await update.message.reply_text(
        f"🤖 Bot: @{{bot_info.username}}\\n"
        f"📛 Name: {{bot_info.first_name}}\\n"
        f"🆔 ID: {{bot_info.id}}\\n"
        f"✅ Status: Running"
    )

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Echo: {{update.message.text}}")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ping", ping))
    app.add_handler(CommandHandler("info", info))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    logger.info("Bot starting...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
'''


def start_bot(bot_id: str) -> bool:
    """Start a hosted bot process"""
    bot_data = get_bot(bot_id)
    if not bot_data:
        logger.error(f"Bot {bot_id} not found")
        return False

    if bot_id in _running_processes:
        proc = _running_processes[bot_id]
        if proc.poll() is None:
            add_bot_log(bot_id, "Bot is already running")
            return True
        else:
            del _running_processes[bot_id]

    try:
        from storage_manager import STORAGE_PATHS
        bot_dir = os.path.join(STORAGE_PATHS["bots"], bot_id)
        script_path = os.path.join(bot_dir, "bot_script.py")

        # Write bot script
        script_content = _create_bot_script(bot_data)
        with open(script_path, "w") as f:
            f.write(script_content)

        log_file_path = os.path.join(bot_dir, "bot.log")

        # Launch process
        with open(log_file_path, "a") as log_file:
            proc = subprocess.Popen(
                [sys.executable, script_path],
                stdout=log_file,
                stderr=log_file,
                cwd=bot_dir,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )

        _running_processes[bot_id] = proc
        update_bot_status(bot_id, "running", f"Bot started (PID: {proc.pid})")
        logger.info(f"Bot {bot_id} started with PID {proc.pid}")

        # Start monitor thread
        _start_monitor(bot_id, proc)
        return True

    except Exception as e:
        logger.error(f"Failed to start bot {bot_id}: {e}")
        update_bot_status(bot_id, "error", f"Start failed: {str(e)}")
        return False


def _start_monitor(bot_id: str, proc: subprocess.Popen):
    """Monitor a bot process and update status when it exits"""
    def monitor():
        proc.wait()
        exit_code = proc.returncode
        if bot_id in _running_processes:
            del _running_processes[bot_id]
        
        bot_data = get_bot(bot_id)
        if bot_data and bot_data.get("status") == "running":
            update_bot_status(bot_id, "stopped", f"Process exited with code {exit_code}")
            logger.info(f"Bot {bot_id} exited with code {exit_code}")

    t = threading.Thread(target=monitor, daemon=True, name=f"monitor-{bot_id}")
    t.start()
    _bot_threads[bot_id] = t


def stop_bot(bot_id: str) -> bool:
    """Stop a running bot"""
    if bot_id not in _running_processes:
        update_bot_status(bot_id, "stopped", "Bot was not running")
        return True

    proc = _running_processes[bot_id]
    try:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

        del _running_processes[bot_id]
        update_bot_status(bot_id, "stopped", "Bot stopped by user")
        logger.info(f"Bot {bot_id} stopped")
        return True
    except Exception as e:
        logger.error(f"Failed to stop bot {bot_id}: {e}")
        update_bot_status(bot_id, "error", f"Stop failed: {str(e)}")
        return False


def restart_bot(bot_id: str) -> bool:
    """Restart a bot"""
    add_bot_log(bot_id, "Restarting bot...")
    stop_bot(bot_id)
    time.sleep(2)
    return start_bot(bot_id)


def get_bot_status(bot_id: str) -> Dict:
    """Get real-time bot status"""
    bot_data = get_bot(bot_id)
    if not bot_data:
        return {"status": "not_found"}

    is_running = False
    pid = None
    mem_mb = 0
    cpu_pct = 0

    if bot_id in _running_processes:
        proc = _running_processes[bot_id]
        if proc.poll() is None:
            is_running = True
            pid = proc.pid
            try:
                import psutil
                ps = psutil.Process(pid)
                mem_mb = round(ps.memory_info().rss / 1024 / 1024, 2)
                cpu_pct = round(ps.cpu_percent(interval=0.1), 2)
            except Exception:
                pass
        else:
            del _running_processes[bot_id]

    return {
        "bot_id": bot_id,
        "name": bot_data.get("name", "Unknown"),
        "status": "running" if is_running else bot_data.get("status", "stopped"),
        "is_running": is_running,
        "pid": pid,
        "memory_mb": mem_mb,
        "cpu_percent": cpu_pct,
        "created_at": bot_data.get("created_at"),
        "last_status_change": bot_data.get("last_status_change"),
        "token_preview": bot_data.get("token", "")[:10] + "..." if bot_data.get("token") else "",
        "owner_id": bot_data.get("owner_id"),
    }


def get_all_statuses() -> List[Dict]:
    """Get status of all bots"""
    all_bots = get_all_bots()
    return [get_bot_status(b["bot_id"]) for b in all_bots]


def cleanup_dead_processes():
    """Remove dead process references"""
    dead = []
    for bot_id, proc in _running_processes.items():
        if proc.poll() is not None:
            dead.append(bot_id)
    for bot_id in dead:
        del _running_processes[bot_id]
        update_bot_status(bot_id, "stopped", "Process found dead during cleanup")
