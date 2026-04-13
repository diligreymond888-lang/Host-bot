"""
Storage Manager - Handles persistent storage for files, bots, and users
Uses filesystem storage compatible with Render's persistent disk
"""
import os
import json
import uuid
import hashlib
import shutil
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Any

logger = logging.getLogger(__name__)

# Render persistent storage path
STORAGE_BASE = os.environ.get("RENDER_STORAGE_PATH", "/opt/render/project/src/storage")

# Fallback for local dev
if not os.path.exists(STORAGE_BASE):
    STORAGE_BASE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "storage")

STORAGE_PATHS = {
    "files": os.path.join(STORAGE_BASE, "files"),
    "bots": os.path.join(STORAGE_BASE, "bots"),
    "users": os.path.join(STORAGE_BASE, "users"),
    "logs": os.path.join(STORAGE_BASE, "logs"),
    "sessions": os.path.join(STORAGE_BASE, "sessions"),
}


def init_storage():
    """Initialize all storage directories"""
    for name, path in STORAGE_PATHS.items():
        os.makedirs(path, exist_ok=True)
        logger.info(f"Storage initialized: {name} -> {path}")
    logger.info(f"Storage base: {STORAGE_BASE}")


# ─── USER STORAGE ────────────────────────────────────────────────────────────

def get_user(user_id: int) -> Dict:
    """Get user data, create if not exists"""
    path = os.path.join(STORAGE_PATHS["users"], f"{user_id}.json")
    if os.path.exists(path):
        with open(path, "r") as f:
            return json.load(f)
    # Create new user
    user = {
        "id": user_id,
        "created_at": datetime.utcnow().isoformat(),
        "bots": [],
        "files": [],
        "is_admin": False,
        "banned": False,
        "total_uploads": 0,
        "storage_used_bytes": 0,
    }
    save_user(user)
    return user


def save_user(user: Dict):
    """Save user data to disk"""
    path = os.path.join(STORAGE_PATHS["users"], f"{user['id']}.json")
    with open(path, "w") as f:
        json.dump(user, f, indent=2)


def get_all_users() -> List[Dict]:
    """Get all registered users"""
    users = []
    user_dir = STORAGE_PATHS["users"]
    for fname in os.listdir(user_dir):
        if fname.endswith(".json"):
            try:
                with open(os.path.join(user_dir, fname)) as f:
                    users.append(json.load(f))
            except Exception:
                pass
    return users


def set_admin(user_id: int, is_admin: bool):
    """Set admin status for a user"""
    user = get_user(user_id)
    user["is_admin"] = is_admin
    save_user(user)


# ─── BOT STORAGE ─────────────────────────────────────────────────────────────

def save_bot(owner_id: int, bot_data: Dict) -> str:
    """Save a hosted bot configuration"""
    bot_id = bot_data.get("bot_id") or str(uuid.uuid4())
    bot_data["bot_id"] = bot_id
    bot_data["owner_id"] = owner_id
    bot_data["created_at"] = bot_data.get("created_at", datetime.utcnow().isoformat())
    bot_data["status"] = bot_data.get("status", "stopped")
    bot_data["logs"] = bot_data.get("logs", [])

    # Save bot config
    bot_dir = os.path.join(STORAGE_PATHS["bots"], bot_id)
    os.makedirs(bot_dir, exist_ok=True)
    with open(os.path.join(bot_dir, "config.json"), "w") as f:
        json.dump(bot_data, f, indent=2)

    # Update user's bot list
    user = get_user(owner_id)
    if bot_id not in user["bots"]:
        user["bots"].append(bot_id)
    save_user(user)

    return bot_id


def get_bot(bot_id: str) -> Optional[Dict]:
    """Get bot configuration"""
    config_path = os.path.join(STORAGE_PATHS["bots"], bot_id, "config.json")
    if os.path.exists(config_path):
        with open(config_path) as f:
            return json.load(f)
    return None


def get_all_bots() -> List[Dict]:
    """Get all registered bots"""
    bots = []
    bots_dir = STORAGE_PATHS["bots"]
    for bot_id in os.listdir(bots_dir):
        config_path = os.path.join(bots_dir, bot_id, "config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path) as f:
                    bots.append(json.load(f))
            except Exception:
                pass
    return bots


def get_user_bots(user_id: int) -> List[Dict]:
    """Get all bots for a user"""
    user = get_user(user_id)
    bots = []
    for bot_id in user.get("bots", []):
        bot = get_bot(bot_id)
        if bot:
            bots.append(bot)
    return bots


def update_bot_status(bot_id: str, status: str, message: str = ""):
    """Update bot running status"""
    bot = get_bot(bot_id)
    if bot:
        bot["status"] = status
        bot["last_status_change"] = datetime.utcnow().isoformat()
        if message:
            add_bot_log(bot_id, message)
        save_bot_direct(bot)


def save_bot_direct(bot_data: Dict):
    """Save bot data directly (without modifying user list)"""
    bot_id = bot_data["bot_id"]
    bot_dir = os.path.join(STORAGE_PATHS["bots"], bot_id)
    os.makedirs(bot_dir, exist_ok=True)
    with open(os.path.join(bot_dir, "config.json"), "w") as f:
        json.dump(bot_data, f, indent=2)


def add_bot_log(bot_id: str, message: str):
    """Add a log entry to a bot"""
    bot = get_bot(bot_id)
    if bot:
        timestamp = datetime.utcnow().isoformat()
        log_entry = f"[{timestamp}] {message}"
        logs = bot.get("logs", [])
        logs.append(log_entry)
        # Keep only last 200 log entries
        bot["logs"] = logs[-200:]
        save_bot_direct(bot)

        # Also write to log file
        log_file = os.path.join(STORAGE_PATHS["bots"], bot_id, "bot.log")
        with open(log_file, "a") as f:
            f.write(log_entry + "\n")


def get_bot_logs(bot_id: str, limit: int = 50) -> List[str]:
    """Get recent bot logs"""
    bot = get_bot(bot_id)
    if bot:
        return bot.get("logs", [])[-limit:]
    return []


def delete_bot(bot_id: str, owner_id: int):
    """Delete a bot and its files"""
    bot_dir = os.path.join(STORAGE_PATHS["bots"], bot_id)
    if os.path.exists(bot_dir):
        shutil.rmtree(bot_dir)

    user = get_user(owner_id)
    if bot_id in user.get("bots", []):
        user["bots"].remove(bot_id)
    save_user(user)


# ─── FILE STORAGE ─────────────────────────────────────────────────────────────

def save_file_record(owner_id: int, file_info: Dict) -> str:
    """Save uploaded file record"""
    file_id = file_info.get("file_id") or str(uuid.uuid4())
    file_info["file_id"] = file_id
    file_info["owner_id"] = owner_id
    file_info["uploaded_at"] = file_info.get("uploaded_at", datetime.utcnow().isoformat())
    file_info["download_count"] = file_info.get("download_count", 0)

    # Save file record
    file_dir = os.path.join(STORAGE_PATHS["files"], file_id)
    os.makedirs(file_dir, exist_ok=True)
    with open(os.path.join(file_dir, "info.json"), "w") as f:
        json.dump(file_info, f, indent=2)

    # Update user storage stats
    user = get_user(owner_id)
    if file_id not in user.get("files", []):
        user.setdefault("files", []).append(file_id)
    user["total_uploads"] = user.get("total_uploads", 0) + 1
    user["storage_used_bytes"] = user.get("storage_used_bytes", 0) + file_info.get("file_size", 0)
    save_user(user)

    return file_id


def get_file(file_id: str) -> Optional[Dict]:
    """Get file record"""
    info_path = os.path.join(STORAGE_PATHS["files"], file_id, "info.json")
    if os.path.exists(info_path):
        with open(info_path) as f:
            return json.load(f)
    return None


def get_all_files() -> List[Dict]:
    """Get all uploaded files"""
    files = []
    files_dir = STORAGE_PATHS["files"]
    for file_id in os.listdir(files_dir):
        info_path = os.path.join(files_dir, file_id, "info.json")
        if os.path.exists(info_path):
            try:
                with open(info_path) as f:
                    files.append(json.load(f))
            except Exception:
                pass
    return sorted(files, key=lambda x: x.get("uploaded_at", ""), reverse=True)


def get_user_files(user_id: int) -> List[Dict]:
    """Get all files for a user"""
    user = get_user(user_id)
    files = []
    for file_id in user.get("files", []):
        file_info = get_file(file_id)
        if file_info:
            files.append(file_info)
    return sorted(files, key=lambda x: x.get("uploaded_at", ""), reverse=True)


def delete_file(file_id: str, owner_id: int):
    """Delete a file record"""
    file_info = get_file(file_id)
    file_dir = os.path.join(STORAGE_PATHS["files"], file_id)
    if os.path.exists(file_dir):
        shutil.rmtree(file_dir)

    user = get_user(owner_id)
    if file_id in user.get("files", []):
        user["files"].remove(file_id)
    if file_info:
        user["storage_used_bytes"] = max(0, user.get("storage_used_bytes", 0) - file_info.get("file_size", 0))
    save_user(user)


def increment_download(file_id: str):
    """Increment download counter for a file"""
    file_info = get_file(file_id)
    if file_info:
        file_info["download_count"] = file_info.get("download_count", 0) + 1
        file_dir = os.path.join(STORAGE_PATHS["files"], file_id)
        with open(os.path.join(file_dir, "info.json"), "w") as f:
            json.dump(file_info, f, indent=2)


# ─── STATS ────────────────────────────────────────────────────────────────────

def get_global_stats() -> Dict:
    """Get global platform statistics"""
    all_users = get_all_users()
    all_bots = get_all_bots()
    all_files = get_all_files()

    total_storage = sum(f.get("file_size", 0) for f in all_files)
    running_bots = sum(1 for b in all_bots if b.get("status") == "running")

    return {
        "total_users": len(all_users),
        "total_bots": len(all_bots),
        "running_bots": running_bots,
        "stopped_bots": len(all_bots) - running_bots,
        "total_files": len(all_files),
        "total_storage_bytes": total_storage,
        "total_downloads": sum(f.get("download_count", 0) for f in all_files),
    }
