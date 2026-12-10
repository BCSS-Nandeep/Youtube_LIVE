# LIVE – YouTube Live Monitor

One FastAPI service that tracks the live, upcoming and ended streams of YouTube channels,
with a monitoring page showing the official player and live chat. No YouTube Data API,
API keys, OAuth or extraction libraries.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000, paste channel URLs, and add them. **Live Now** (`/live`) shows every
running stream across your channels. To run the tests: `pip install -r requirements-dev.txt`,
then `python -m pytest`.

Settings are optional; see `.env.example`.

## Production

**The app has no login. Do not put it on the internet as it is.** Anyone who can reach it can add
and delete channels.

- Bind to this machine (`uvicorn app.main:app --host 127.0.0.1 --port 8000`) and put a reverse
  proxy in front that provides HTTPS and a password. Pass the original `Host` header through, as
  the chat embed uses it. The proxy password also covers `/docs`.
- Run **one** process (no `--workers`). The scheduler, request spacing and caches live in memory,
  so extra processes would multiply the requests sent to YouTube.
- Install `requirements.txt` only. Versions are minimums; run `pip freeze` on a tested install to
  pin them.
- Back up `data/live.db`.
- YouTube challenges server and cloud addresses more readily than home connections, so expect
  more bot checks than during development.

## Live updating

- An open stream page updates itself. YouTube is re-checked at most once per
  60 seconds per watched video, however many tabs are open.
- Channel lists refresh in the background every `REFRESH_INTERVAL_SECONDS` (180), and open
  list pages pick the changes up within 30 seconds.

This is near real time, not instant: YouTube offers these public pages no push feed.

## Public API (for other apps and plugins)

Read-only, versioned, and off until you set `API_KEYS`. Send the key as `X-API-Key`.

| Route | Returns |
|---|---|
| `GET /api/v1/channels` | Monitored channels |
| `GET /api/v1/streams?status=LIVE&channel_id=UC…&limit=50&offset=0` | Paged streams |
| `GET /api/v1/streams/{video_id}` | One stream |

It serves stored data only, so API clients cannot make this server request YouTube more often.
Likes and total views are filled in when a stream's video page has been fetched, else `null`.

Before offering it to other people:

- The other `/api/...` routes, including add and delete, have **no authentication**. Expose only
  `/api/v1/` through a reverse proxy with HTTPS.
- There is no per-key rate limit, usage metering or webhooks yet.
- Redistributing data scraped from YouTube is a much bigger terms-of-service risk than personal
  use.

## Accepted channel input

`youtube.com/@handle`, `youtube.com/channel/UC…`, `youtube.com/c/name`,
`youtube.com/user/name`, a bare `@handle`, or a bare channel ID.

A plain name also works if it matches the handle: "Sky News" is tried as `@SkyNews`. It is not a
search (`/results` is disallowed by YouTube's `robots.txt`), so check the matched channel.

## Where the data comes from

| Data | Source |
|---|---|
| Stream list, title, thumbnail, status, viewers | `/channel/<id>/streams` page |
| Exact scheduled/start/end time, embeddability, chat availability | `/watch` page |

Observed on real pages in December 2026:

- Page data arrives either as `var ytInitialData = …` or as a `<script type="application/json">`
  tag. Both are handled.
- A channel without a Live tab returns its Home tab. Those videos are ignored.
- The listing's "Scheduled for …" text does not state its time zone and did not match the
  viewer's, so exact times come only from watch pages.

## Limitations

- **First page only.** About 30 streams per channel. Loading more uses `/youtubei/`, which
  YouTube's `robots.txt` disallows, so it is not called. The dashboard says when more exist.
- **Bot challenges.** YouTube may answer watch pages with "Sign in to confirm you're not a
  bot". The app then stops requesting watch pages for 30 minutes and does not try to get
  around it. Lists keep updating; some exact times stay unavailable.
- **Rate limits.** HTTP 429/403, CAPTCHA or consent pages pause all requests (15 minutes,
  doubling to 2 hours).
- **Details fill in gradually.** At most 5 watch pages per channel refresh.
- **Viewer counts** on cards are YouTube's rounded figures from the channel list; the stream page
  shows the exact number. Share counts are not published by YouTube.
- **Chat** is YouTube's own iframe; the app cannot read or store messages. Its tabs (Top chat,
  Live chat, Split) are two copies of it. The app cannot set their mode, so on each stream you
  choose **Live chat** in the second one. The sign-in bar is cropped out, so you cannot send
  messages here, and a YouTube layout change could make the crop miss.
- **Rewind** works only if the channel allows it, and as far back as YouTube keeps the stream.
- **Autoplay** with sound is up to the browser; otherwise the video starts muted.
- Chat may stay blank on mobile browsers or when third-party cookies are blocked.
  `app/services/chat_service.py` holds the interface for a future authorised collector.
- **Page layout changes** on YouTube's side can break parsing. The app then shows an error and
  keeps the cached data.
- **Terms of service.** YouTube's terms restrict automated access without permission. Review
  them before relying on this beyond personal experiments.

## Database

SQLite at `data/live.db` on the server, created on first start and ignored by git. Each install
has its own data; copy that file to move it. It is accessed through SQLAlchemy, so a later
PostgreSQL move means changing `database_url` in `app/config.py` (untested). Tables and any
new optional columns are added automatically; there is no full migration tool.

## Layout

```
app/
  main.py, config.py, database.py, templating.py
  models/  schemas/  routes/  templates/  static/  utils/
  services/  youtube_page  channel_resolver  stream_extractor  stream_classifier
             refresh_service  queries  chat_service
tests/
```

Besides the routes in the brief, FastAPI's API docs are at `/docs`.
