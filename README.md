# 🤖 Telegram Bot Hosting Platform

A full-featured Telegram bot hosting platform with a web control panel, deployable on Render.

## Features

- 🤖 **Host Telegram Bots** — Add, start, stop, restart bots via Telegram or web panel
- 📁 **File Storage** — Upload and manage files through Telegram
- 📊 **Web Dashboard** — Full control panel with real-time stats
- 👥 **Multi-User** — Supports multiple users, each with up to 5 hosted bots
- 📋 **Live Logs** — Real-time bot logs in web panel and Telegram
- 🔒 **Admin Controls** — Broadcast, manage users, view global stats
- 💾 **Render Storage** — Persistent disk storage on Render

---

## 🚀 Deploy on Render

### Step 1 — Push to GitHub

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/YOUR_USERNAME/telegram-hosting-bot.git
git push -u origin main
```

### Step 2 — Create Render Web Service

1. Go to [https://render.com](https://render.com)
2. Click **New +** → **Web Service**
3. Connect your GitHub repository
4. Fill in the settings:

| Setting | Value |
|---|---|
| **Name** | `telegram-hosting-bot` |
| **Region** | Oregon (US West) |
| **Branch** | `main` |
| **Runtime** | Python 3 |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `python main.py` |
| **Plan** | Free (or Starter for persistent disk) |

### Step 3 — Set Environment Variables

In Render → Environment tab, add:

| Key | Value |
|---|---|
| `BOT_TOKEN` | `8779579899:AAFs0SiNnt_gzInrbxP5wQB49mLmBKoD520` |
| `API_ID` | `31802482` |
| `API_HASH` | `184c16c584a0e350a252271029cf7eb7` |
| `ADMIN_USERNAME` | `admin` |
| `ADMIN_PASSWORD` | `your_secure_password` |
| `WEB_SECRET_KEY` | `any_random_long_string` |
| `PORT` | `10000` |
| `RENDER_STORAGE_PATH` | `/opt/render/project/src/storage` |
| `WEB_PANEL_URL` | `https://YOUR-APP.onrender.com` (set after first deploy) |

### Step 4 — Add Persistent Disk (REQUIRED for data persistence)

> ⚠️ Render's free tier does NOT have persistent disk. You need at least the **Starter** plan ($7/mo) for disk storage. Without it, data resets on every deploy.

1. In your Render service → **Disks** tab
2. Click **Add Disk**
3. Settings:
   - Name: `hosting-storage`
   - Mount Path: `/opt/render/project/src/storage`
   - Size: `10 GB`

### Step 5 — Deploy

Click **Deploy** and wait ~3-5 minutes for the build.

### Step 6 — Set WEB_PANEL_URL

After deploy, copy your Render URL (e.g. `https://telegram-hosting-bot.onrender.com`) and add it as the `WEB_PANEL_URL` environment variable, then redeploy.

---

## 🌐 Web Panel Access

- URL: `https://YOUR-APP.onrender.com`
- Default login: `admin` / `admin123`
- **Change password** via `ADMIN_PASSWORD` environment variable

---

## 🤖 Telegram Bot Commands

### User Commands
| Command | Description |
|---|---|
| `/start` | Welcome message + menu |
| `/help` | Full command list |
| `/addbottoken <token>` | Add a bot by its token |
| `/mybots` | List your hosted bots |
| `/startbot <bot_id>` | Start a bot |
| `/stopbot <bot_id>` | Stop a bot |
| `/restartbot <bot_id>` | Restart a bot |
| `/botstatus <bot_id>` | Get bot status & resource usage |
| `/botlogs <bot_id>` | View recent bot logs |
| `/deletebot <bot_id>` | Delete a bot permanently |
| `/myfiles` | List uploaded files |
| `/status` | Platform status & system info |
| `/panel` | Web panel link |

### Admin Commands
| Command | Description |
|---|---|
| `/stats` | Global platform statistics |
| `/allusers` | List all users |
| `/setadmin <user_id>` | Grant admin to a user |
| `/broadcast <message>` | Send message to all users |

### File Upload
Send any **file, photo, video, audio, or voice** message to the bot to upload it.

---

## 📁 Project Structure

```
telegram-hosting-bot/
├── main.py              # Entry point (runs bot + web panel)
├── telegram_bot.py      # Telegram bot handlers
├── web_panel.py         # Flask web dashboard
├── bot_manager.py       # Bot process manager
├── storage_manager.py   # File/user/bot persistence
├── requirements.txt     # Python dependencies
├── render.yaml          # Render deployment config
├── Procfile             # Process definition
├── runtime.txt          # Python version
├── templates/           # HTML templates
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── bots.html
│   ├── bot_detail.html
│   ├── files.html
│   └── users.html
└── storage/             # Auto-created, mounted from Render disk
    ├── bots/            # Bot configs, scripts, logs
    ├── files/           # File metadata
    ├── users/           # User profiles
    ├── logs/            # System logs
    └── sessions/        # Telegram sessions
```

---

## ⚙️ How Bot Hosting Works

1. User sends `/addbottoken <their_bot_token>` to your platform bot
2. The platform validates the token with Telegram API
3. A bot configuration is saved to disk
4. User clicks **Start** → platform spawns a Python subprocess running the bot
5. Logs are captured and stored
6. User can start/stop/restart from Telegram or web panel
7. Each bot gets up to 5 bots per user limit

---

## 🔧 Local Development

```bash
# Clone and setup
pip install -r requirements.txt

# Copy and configure env
cp .env.example .env
# Edit .env with your credentials

# Run
python main.py
```

Web panel: http://localhost:10000

---

## 🛡️ Security Notes

- Change `ADMIN_PASSWORD` before deploying
- Set a strong random `WEB_SECRET_KEY`
- The platform runs user bots as subprocesses — consider sandboxing for production
- Bot tokens are stored in plain JSON on disk — use encryption for sensitive deployments

---

## 📝 Notes

- **Free Render tier**: Service sleeps after 15 min of inactivity — bot will miss messages while sleeping. Upgrade to Starter plan to avoid this.
- **Persistent disk**: Required for data to survive redeploys. Available on paid plans.
- **Bot subprocess**: Each hosted bot runs as a subprocess. On free tier with 512MB RAM, you can host ~3-5 simple bots simultaneously.
