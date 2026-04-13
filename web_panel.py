"""
Web Control Panel - Flask application
Provides a full dashboard for managing the hosting platform
"""
import os
import json
import logging
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, redirect, url_for,
    request, session, jsonify, flash, send_file
)
from flask_socketio import SocketIO, emit

from storage_manager import (
    get_user, save_user, get_all_users,
    get_bot, get_all_bots, get_user_bots,
    get_all_files, get_user_files, get_file,
    add_bot_log, get_bot_logs, get_global_stats,
    init_storage
)
from bot_manager import (
    start_bot, stop_bot, restart_bot,
    get_bot_status, get_all_statuses,
    cleanup_dead_processes
)

import psutil
import humanize

logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.environ.get("WEB_SECRET_KEY", "dev-secret-key-change-me")
socketio = SocketIO(app, async_mode="eventlet", cors_allowed_origins="*")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")


def format_size(b):
    return humanize.naturalsize(b or 0, binary=True)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# ─── AUTH ──────────────────────────────────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session["logged_in"] = True
            session["username"] = username
            return redirect(url_for("dashboard"))
        flash("Invalid credentials", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ─── DASHBOARD ────────────────────────────────────────────────────────────────

@app.route("/")
@login_required
def dashboard():
    stats = get_global_stats()
    all_bots_status = get_all_statuses()
    recent_files = get_all_files()[:5]

    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    system = {
        "cpu": cpu,
        "mem_percent": mem.percent,
        "mem_used": format_size(mem.used),
        "mem_total": format_size(mem.total),
        "disk_percent": disk.percent,
        "disk_used": format_size(disk.used),
        "disk_total": format_size(disk.total),
    }

    return render_template(
        "dashboard.html",
        stats=stats,
        bots=all_bots_status,
        recent_files=recent_files,
        system=system,
        format_size=format_size
    )


# ─── BOTS ─────────────────────────────────────────────────────────────────────

@app.route("/bots")
@login_required
def bots_page():
    all_bots = get_all_bots()
    statuses = {s["bot_id"]: s for s in get_all_statuses()}
    return render_template("bots.html", bots=all_bots, statuses=statuses)


@app.route("/bots/<bot_id>")
@login_required
def bot_detail(bot_id):
    bot = get_bot(bot_id)
    if not bot:
        flash("Bot not found", "error")
        return redirect(url_for("bots_page"))
    status = get_bot_status(bot_id)
    logs = get_bot_logs(bot_id, 100)
    return render_template("bot_detail.html", bot=bot, status=status, logs=logs)


@app.route("/bots/<bot_id>/start", methods=["POST"])
@login_required
def api_start_bot(bot_id):
    success = start_bot(bot_id)
    return jsonify({"success": success, "message": "Bot started" if success else "Failed to start"})


@app.route("/bots/<bot_id>/stop", methods=["POST"])
@login_required
def api_stop_bot(bot_id):
    success = stop_bot(bot_id)
    return jsonify({"success": success, "message": "Bot stopped" if success else "Failed to stop"})


@app.route("/bots/<bot_id>/restart", methods=["POST"])
@login_required
def api_restart_bot(bot_id):
    success = restart_bot(bot_id)
    return jsonify({"success": success, "message": "Bot restarted" if success else "Failed to restart"})


@app.route("/bots/<bot_id>/status")
@login_required
def api_bot_status(bot_id):
    status = get_bot_status(bot_id)
    return jsonify(status)


@app.route("/bots/<bot_id>/logs")
@login_required
def api_bot_logs(bot_id):
    logs = get_bot_logs(bot_id, 100)
    return jsonify({"logs": logs})


# ─── FILES ─────────────────────────────────────────────────────────────────────

@app.route("/files")
@login_required
def files_page():
    all_files = get_all_files()
    return render_template("files.html", files=all_files, format_size=format_size)


# ─── USERS ─────────────────────────────────────────────────────────────────────

@app.route("/users")
@login_required
def users_page():
    all_users = get_all_users()
    for u in all_users:
        u["bots_count"] = len(u.get("bots", []))
        u["files_count"] = len(u.get("files", []))
        u["storage_str"] = format_size(u.get("storage_used_bytes", 0))
    return render_template("users.html", users=all_users)


@app.route("/users/<int:user_id>/toggle-admin", methods=["POST"])
@login_required
def toggle_admin(user_id):
    user = get_user(user_id)
    user["is_admin"] = not user.get("is_admin", False)
    save_user(user)
    return jsonify({"success": True, "is_admin": user["is_admin"]})


# ─── API ──────────────────────────────────────────────────────────────────────

@app.route("/api/stats")
@login_required
def api_stats():
    stats = get_global_stats()
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    stats["cpu"] = cpu
    stats["mem_percent"] = mem.percent
    stats["total_storage_str"] = format_size(stats["total_storage_bytes"])
    return jsonify(stats)


@app.route("/api/system")
@login_required
def api_system():
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    return jsonify({
        "cpu": cpu,
        "mem_percent": mem.percent,
        "mem_used": format_size(mem.used),
        "mem_total": format_size(mem.total),
        "disk_percent": disk.percent,
        "disk_used": format_size(disk.used),
        "disk_total": format_size(disk.total),
        "timestamp": datetime.utcnow().isoformat()
    })


@app.route("/api/bots/all-status")
@login_required
def api_all_statuses():
    return jsonify(get_all_statuses())


# ─── SOCKETIO ─────────────────────────────────────────────────────────────────

@socketio.on("connect")
def on_connect():
    emit("connected", {"status": "ok"})


@socketio.on("request_stats")
def on_request_stats():
    stats = get_global_stats()
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    stats["cpu"] = cpu
    stats["mem_percent"] = mem.percent
    emit("stats_update", stats)


@socketio.on("request_bot_status")
def on_request_bot_status(data):
    bot_id = data.get("bot_id")
    if bot_id:
        status = get_bot_status(bot_id)
        emit("bot_status_update", status)


def create_app():
    init_storage()
    return app


if __name__ == "__main__":
    init_storage()
    port = int(os.environ.get("PORT", 10000))
    socketio.run(app, host="0.0.0.0", port=port, debug=False)
