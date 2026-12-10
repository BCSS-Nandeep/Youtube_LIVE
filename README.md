# LIVE – YouTube Live Monitor

Track the live, upcoming and ended streams of the YouTube channels you care about, watch them on
one screen, and share that data with your own clients through an API.

It is a single Python application. It reads publicly accessible YouTube pages: no YouTube Data
API, API keys, Google OAuth, yt-dlp or paid scraping services.

**To install and run it, follow [SETUP.md](SETUP.md).** The short version:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open http://localhost:8000.

## Contents

- [What it does](#what-it-does)
- [Screens](#screens)
- [Adding channels](#adding-channels)
- [How updating works](#how-updating-works)
- [API for clients](#api-for-clients)
- [Security](#security)
- [Where the data comes from](#where-the-data-comes-from)
- [Limitations](#limitations)
- [Technology and project layout](#technology-and-project-layout)

## What it does

- Follows any number of channels and sorts their streams into **Live**, **Upcoming** and **Ended**.
- Shows title, thumbnail, viewers, views, likes and start times when YouTube publishes them.
  Missing values are left empty, never invented.
- Plays a stream with YouTube's official player and live chat on one screen, with Top chat,
  Live chat and a side-by-side Split view.
- Refreshes in the background.
- Gives each client an API key and a separate channel list. Clients cannot see each other's data.

## Screens

| Screen | Address | Use it to |
|---|---|---|
| Dashboard | `/` | Add channels and browse all streams |
| Live Now | `/live` | See every stream broadcasting now |
| Channels | `/channels` | Refresh or remove channels |
| Stream | `/live/<video id>` | Watch the video and chat |
| Clients | `/clients` | Create clients, keys and channel limits |
| API Docs | `/developers` | Try each endpoint and download client documents |

These screens are for you, the owner. Clients use only the API.

## Adding channels

Accepted forms:

| Form | Example |
|---|---|
| Handle link | `https://www.youtube.com/@TV9TeluguLive` |
| Handle | `@TV9TeluguLive` |
| Channel ID or link | `UC…`, `youtube.com/channel/UC…` |
| Older links | `youtube.com/c/name`, `youtube.com/user/name` |
| Plain name | `Sky News` |

A plain name works only if it matches the handle ("Sky News" is tried as `@SkyNews`). It is not a
search, because YouTube's `robots.txt` disallows `/results`. Check that the right channel was added.

## How updating works

| What | How often |
|---|---|
| Channel stream lists, status, viewers | Every `REFRESH_INTERVAL_SECONDS` (default 180) |
| An open stream page | At most once per 60 seconds per video, however many tabs are open |
| Open list pages | Pick up stored changes within 30 seconds |
| Views, likes and exact times | Read about once per stream status, so they are not kept current |

This is near real time, not instant. YouTube offers these public pages no push feed.

Requests to YouTube are spaced two seconds apart across the whole app. Because of that, a very
large number of channels makes each refresh round take longer than the interval. Roughly 60–90
channels is the estimated comfortable size at 3 minutes; this has not been tested.

## API for clients

Base address: `/api/v1`. Send the key in the `X-API-Key` header.

| Method and path | Does |
|---|---|
| `GET /health` | Server status and a greeting. The key is optional. |
| `GET /channels` | The client's channels |
| `GET /channels/info?channel=` | One channel, by link, handle, ID or name |
| `POST /channels` | Follow a channel |
| `DELETE /channels/{channel}` | Stop following a channel |
| `GET /streams` | Streams, filtered by status or channel |
| `GET /streams/{video_id}` | One stream |

```bash
curl -H "X-API-Key: THEIR_KEY" "https://your-server/api/v1/streams?status=live"
```

Full instructions for clients are in [developer-docs/](developer-docs/). Send them those files
(or use **API Docs → Download**) together with their key.

**Managing clients.** Use the **Clients** tab, or the terminal:

```bash
python -m app.clients add "Client name" --limit 10   # prints the key once; 0 = unlimited
python -m app.clients assign "Client name" @handle   # optional; they can also add their own
python -m app.clients list
python -m app.clients disable "Client name"          # also: enable, new-key, limit, unassign
```

**How sharing works.**

- A channel followed by several clients is stored and checked only once.
- A client removing a channel removes it from their own list only.
- Deleting a channel on your screens removes it for every client.
- Adding channels is limited to 20 per hour per client. There is no other rate limit, usage
  metering or webhooks.

## Security

- Set `ADMIN_PASSWORD` before going online. Without it, your screens answer only to the computer
  running the app.
- Use HTTPS. Keys and the password travel in request headers.
- Only a fingerprint (hash) of each API key is stored. A lost key cannot be recovered; issue a
  new one.
- The app never bypasses CAPTCHAs, sign-in walls or other YouTube protections. When blocked, it
  pauses and keeps showing stored data.
- `.env`, the database and key files are excluded from git.

## Where the data comes from

| Data | Source |
|---|---|
| Stream list, title, thumbnail, status, viewers | `/channel/<id>/streams` page |
| Exact scheduled, start and end time, views, likes, whether it can be embedded, chat | `/watch` page |

Observed on real pages in December 2026:

- Page data arrives either as `var ytInitialData = …` or as a `<script type="application/json">`
  tag. Both are handled.
- A channel without a Live tab returns its Home tab. Those videos are ignored.
- The listing's "Scheduled for …" text does not state its time zone, so exact times come only
  from watch pages.

Times are stored and returned by the API in UTC (the trailing `Z` in `2026-12-10T10:30:34Z`).

## Limitations

**Data**

- Only the first page of a channel's streams is read (about 30). Loading more uses
  `/youtubei/`, which `robots.txt` disallows. The dashboard says when more exist.
- Details fill in gradually: at most 5 watch pages per channel refresh.
- Viewer counts on cards are YouTube's rounded figures; the stream page shows the exact number.
- Share counts are not published by YouTube.
- A change to YouTube's page layout can break parsing. The app then shows an error and keeps the
  stored data.

**Blocking**

- YouTube may answer watch pages with "Sign in to confirm you're not a bot". The app stops
  requesting watch pages for 30 minutes. Lists keep updating.
- HTTP 429 or 403, CAPTCHA or consent pages pause all requests (15 minutes, doubling to 2 hours).
- Server and cloud addresses are challenged more readily than home connections.

**Player and chat**

- Chat is YouTube's own embedded box. The app cannot read, store or send messages.
- The app cannot choose the chat mode, so in Split view you pick **Live chat** in the second box.
  A YouTube layout change could affect how the box is cropped.
- Chat may stay blank on mobile browsers or when third-party cookies are blocked.
- Rewind works only if the channel allows it.
- Browsers may block autoplay with sound, so the video can start muted.
- `app/services/chat_service.py` holds the interface for a future authorised chat collector.

**Legal**

- YouTube's terms restrict automated access without permission. Giving this data to clients is a
  bigger risk than personal use. Review the terms before relying on it.

## Technology and project layout

Python, FastAPI, Jinja2 templates, plain JavaScript and CSS, Requests, BeautifulSoup, Pydantic and
SQLAlchemy over SQLite. No Node.js or build step.

```
app/
  main.py              starts the application
  logs.py              daily log files, kept for 3 days
  config.py            settings
  database.py          database connection and automatic column upgrades
  security.py          owner password protection
  clients.py           client management from the terminal
  models/              database tables
  schemas/             request and response shapes
  routes/              pages and API endpoints
  services/            reading YouTube pages, refreshing, queries, client keys
  templates/  static/  the screens
  utils/               time helpers
developer-docs/        documents to give clients
tests/                 automated tests
data/                  the database (created on first start, not in git)
logs/                  last 3 days of logs (not in git)
```

The database is `data/live.db`; see [SETUP.md](SETUP.md#8-update-back-up-and-move) for backups.
Logs are kept for 3 days in `logs/`.
Moving to PostgreSQL would mean changing `database_url` in `app/config.py` and installing a
driver; this is untested. There is no full migration tool.
