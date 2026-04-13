"""
Main Application Entry Point
Runs both the Telegram bot and Web Panel simultaneously
"""
import os
import sys
import logging
import threading
import signal
import time

import colorlog

# ─── LOGGING SETUP ────────────────────────────────────────────────────────────

handler = colorlog.StreamHandler()
handler.setFormatter(colorlog.ColoredFormatter(
    "%(log_color)s%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    log_colors={
        "DEBUG": "cyan",
        "INFO": "green",
        "WARNING": "yellow",
        "ERROR": "red",
        "CRITICAL": "bold_red",
    }
))

logging.basicConfig(level=logging.INFO, handlers=[handler])
logger = logging.getLogger("main")

# Silence noisy libraries
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)

# ─── INIT STORAGE ─────────────────────────────────────────────────────────────

from storage_manager import init_storage
init_storage()


# ─── BOT THREAD ───────────────────────────────────────────────────────────────

def run_telegram_bot():
    """Run Telegram bot in a separate thread"""
    logger.info("Starting Telegram Bot...")
    try:
        from telegram_bot import run_bot
        run_bot()
    except Exception as e:
        logger.error(f"Telegram bot crashed: {e}", exc_info=True)


# ─── WEB PANEL ────────────────────────────────────────────────────────────────

def run_web_panel():
    """Run the Flask web panel"""
    logger.info("Starting Web Panel...")
    try:
        from web_panel import app, socketio
        port = int(os.environ.get("PORT", 10000))
        logger.info(f"Web panel starting on port {port}")
        socketio.run(
            app,
            host="0.0.0.0",
            port=port,
            debug=False,
            use_reloader=False,
            log_output=False
        )
    except Exception as e:
        logger.error(f"Web panel crashed: {e}", exc_info=True)


# ─── CLEANUP SCHEDULER ────────────────────────────────────────────────────────

def run_cleanup_scheduler():
    """Periodically cleanup dead bot processes"""
    from bot_manager import cleanup_dead_processes
    while True:
        try:
            cleanup_dead_processes()
        except Exception as e:
            logger.warning(f"Cleanup error: {e}")
        time.sleep(30)


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    logger.info("=" * 60)
    logger.info("🚀 Telegram Bot Hosting Platform Starting")
    logger.info("=" * 60)

    # Start cleanup in background
    cleanup_thread = threading.Thread(
        target=run_cleanup_scheduler,
        daemon=True,
        name="cleanup-scheduler"
    )
    cleanup_thread.start()

    # Start Telegram bot in background thread
    bot_thread = threading.Thread(
        target=run_telegram_bot,
        daemon=True,
        name="telegram-bot"
    )
    bot_thread.start()
    logger.info("✅ Telegram bot thread started")

    # Give bot a moment to initialize
    time.sleep(2)

    # Run web panel in main thread (blocking)
    logger.info("✅ Starting web panel (main thread)")
    run_web_panel()


if __name__ == "__main__":
    main()
