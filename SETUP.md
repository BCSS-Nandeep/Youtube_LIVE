# Setup guide

How to install, configure and run LIVE, first on your own computer and then on a server.

- [1. What you need](#1-what-you-need)
- [2. Install](#2-install)
- [3. Configure](#3-configure)
- [4. Run](#4-run)
- [5. First use](#5-first-use)
- [6. Put it on a server](#6-put-it-on-a-server)
- [7. Logs](#7-logs)
- [8. Update, back up and move](#8-update-back-up-and-move)
- [9. Problems and fixes](#9-problems-and-fixes)

## 1. What you need

| Need | Detail |
|---|---|
| Python | 3.11 or newer |
| Internet | The app reads public YouTube pages |
| Browser | Any current browser |

You do **not** need Node.js, a database server, a Google account, a Google Cloud project or a
YouTube API key.

Check your Python version:

```bash
python3 --version
```

## 2. Install

Run these inside the project folder (the one that contains `requirements.txt`).

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

The first line creates a private Python environment in `.venv`. Activate it (second line) every
time you open a new terminal.

## 3. Configure

**On your own computer you can skip this step.** The app runs with no configuration.

To change a setting, copy the example file and edit the copy:

```bash
cp .env.example .env
```

| Setting | Default | Needed | What it does |
|---|---|---|---|
| `ADMIN_PASSWORD` | empty | **Required on a server** | Password for your own screens. Any user name is accepted. |
| `REFRESH_INTERVAL_SECONDS` | `180` | Optional | How often each channel is checked. Lowest allowed is `120`. |

When `ADMIN_PASSWORD` is empty, your screens open only on the computer that runs the app, at
`localhost` or `127.0.0.1`. Client API keys work either way.

To make a strong password:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

Restart the app after changing `.env`. Never commit `.env` to git; `.gitignore` already
excludes it.

The database needs no setup. It is a single file, `data/live.db`, created on the first start.

## 4. Run

```bash
source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000. Press `Ctrl+C` to stop.

| Option | Use it when |
|---|---|
| `--host 127.0.0.1` | Only this computer, or a server behind a web proxy (recommended) |
| `--host 0.0.0.0` | Other devices on your network must reach it. Set `ADMIN_PASSWORD` first. |
| `--port 8001` | Port 8000 is already taken |
| `--reload` | You are editing the code. Do not use on a server. |

Run only **one** copy, and do not add `--workers`. The refresh timer and the spacing between
YouTube requests live in memory, so extra copies send YouTube extra requests.

## 5. First use

1. Open the **Dashboard** and add a channel. A link, an `@handle` or a channel ID works.
2. Wait a few moments for its streams to appear. Exact times and view counts fill in gradually.
3. Open **Live Now** to see everything currently broadcasting.
4. Check that the server is healthy: http://localhost:8000/api/v1/health

To give someone else API access:

1. Open the **Clients** tab and add a client. Copy the key; it is shown only once.
2. Open **API Docs**, choose **Download**, and send the client those documents with their key.

The same can be done in a terminal:

```bash
python -m app.clients add "Client name" --limit 10   # 0 means unlimited
python -m app.clients list
python -m app.clients --help                         # all commands
```

## 6. Put it on a server

The examples below are for a Linux server (Ubuntu or similar) with a domain name. They are a
starting point and have not been run by this project, so test each step. Replace
`live.example.com`, `/opt/live` and the user name `live` with your own.

### 6.1 Copy and install

Create a user for the app, put the project in `/opt/live`, then follow steps 2 and 3 there.
Set `ADMIN_PASSWORD`. Do not copy `.venv` from another computer; create it on the server.

```bash
sudo useradd --system --home /opt/live live
sudo chown -R live:live /opt/live
sudo chmod 600 /opt/live/.env
```

### 6.2 Keep it running

Create `/etc/systemd/system/live.service`:

```ini
[Unit]
Description=LIVE YouTube monitor
After=network-online.target
Wants=network-online.target

[Service]
User=live
WorkingDirectory=/opt/live
ExecStart=/opt/live/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now live
sudo systemctl status live
```

### 6.3 Add HTTPS

API keys and your password travel in request headers, so HTTPS is required. With nginx, create
`/etc/nginx/sites-available/live`:

```nginx
server {
    listen 80;
    server_name live.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/live /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d live.example.com     # free HTTPS certificate
```

- Keep both `Host` and `X-Forwarded-For` lines. The app uses them, and the chat box needs the
  real host name.
- Do not add a proxy password on `/api/v1/`, or clients cannot reach the API.
- Open only ports 80 and 443 in the firewall. Port 8000 stays private.

### 6.4 Check before sharing

| Check | Expected |
|---|---|
| `https://live.example.com/api/v1/health` | Opens without a password |
| `https://live.example.com/` | Asks for a password |
| `https://live.example.com/api/v1/channels` | Refused without an API key |

## 7. Logs

The app saves its logs in `logs/`, one file per day, and **keeps 3 days** (today and the two
before). Older files are deleted automatically. The refresh history inside the database follows
the same 3-day limit. There is nothing to configure.

```bash
tail -f logs/live-$(date +%F).log      # watch today's log
```

To keep more or fewer days, change `KEEP_DAYS` in `app/logs.py` and restart.

On a server, systemd and nginx also keep their own copies, which this app does not control. To
trim the systemd journal to 3 days (this affects every service on the server):

```bash
sudo journalctl --vacuum-time=3d
```

nginx logs are rotated by `/etc/logrotate.d/nginx`; set `rotate 3` with `daily` there.

## 8. Update, back up and move

**Update** the code, then:

```bash
.venv/bin/pip install -r requirements.txt
sudo systemctl restart live
```

New tables and new optional columns are added to the database automatically. Back it up first.

**Back up** safely, even while the app is running:

```bash
python3 -c "import sqlite3; s=sqlite3.connect('data/live.db'); d=sqlite3.connect('data/backup.db'); s.backup(d); d.close(); s.close()"
```

Do not just copy `live.db` while the app runs: recent changes may still be in `live.db-wal`.

**Move** to another computer: make a backup as above, copy it to the new computer and name it
`data/live.db`. Client keys keep working.

**What is in `data/`:**

| File | Meaning |
|---|---|
| `live.db` | The database |
| `live.db-wal`, `live.db-shm` | SQLite working files. Leave them alone. |
| Any other `.db` file | A backup copy. The app never reads it. |

## 9. Problems and fixes

| Problem | Fix |
|---|---|
| `command not found: uvicorn` | Activate the environment: `source .venv/bin/activate` |
| `Address already in use` | The app is already running, or use `--port 8001` |
| "Set ADMIN_PASSWORD to use this from another computer." | Add `ADMIN_PASSWORD` to `.env` and restart |
| Browser keeps asking for a password | Check the password in `.env`; the user name can be anything |
| Client gets `401` | Wrong key, or the client is switched off. Issue a new key on the **Clients** tab. |
| Exact times or views are missing | YouTube does not always publish them, and may show a bot check. They are not guessed. |
| All data stops updating | YouTube rate limited the server. The app pauses (15 minutes, up to 2 hours) and resumes. |
| Chat is blank | The browser is blocking third-party cookies, or the stream has no chat |
| `database is locked` | Make sure only one copy of the app is running |

## For developers: tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use sample pages and a temporary database. They do not contact YouTube.
