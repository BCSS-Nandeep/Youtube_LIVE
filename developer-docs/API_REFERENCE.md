# LIVE API: Reference

Base address: `https://YOUR-LIVE-SERVER/api/v1`

Every request except the health check needs the header `X-API-Key: YOUR_API_KEY`
(`Authorization: Bearer YOUR_API_KEY` also works). Answers are JSON.
Everything is limited to the channels in your own list.

## Endpoints

| Endpoint | What it does |
|---|---|
| `GET /health` | Says whether the server is working, and greets you. No key needed |
| `GET /channels` | Lists your channels, sorted by name |
| `GET /channels/info?channel=...` | One channel, with subscriber text and stream counts |
| `POST /channels` | Adds a channel to your list |
| `DELETE /channels/{channel_id}` | Removes a channel from your list |
| `GET /streams` | Lists streams from your channels |
| `GET /streams/{video_id}` | One stream |

## GET /health

Needs no API key, so you can point an uptime monitor at it. Send your key to also see your account:

```bash
curl -H "X-API-Key: YOUR_API_KEY" "https://YOUR-LIVE-SERVER/api/v1/health"
```

```json
{ "message": "Hello Acme Media! The LIVE API is working.",
  "client": { "name": "Acme Media", "channels_used": 3, "max_channels": 10 },
  "status": "ok", "database": "ok", "youtube": "ok",
  "last_check": "2026-12-10T10:01:55Z", "time": "2026-12-10T10:02:30Z" }
```

| Field | Meaning |
|---|---|
| `message` | A greeting that says how the server is. With a wrong key, it tells you so |
| `client` | Your name, channels used and limit (`max_channels` null means no limit). Null without a valid key |
| `status` | `ok`; `degraded` when YouTube access is paused, so data may be old; `down` (with code `503`) |
| `database` | `ok` or `error` |
| `youtube` | `ok` or `paused` |
| `last_check` | When the server last checked any channel, or null |
| `time` | The server's clock, in UTC |

## GET /channels

Returns an array of channel objects.

```json
[
  {
    "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx",
    "name": "Example News",
    "url": "https://www.youtube.com/@ExampleNews",
    "thumbnail": "https://yt3.googleusercontent.com/example",
    "last_checked": "2026-12-10T10:01:55Z"
  }
]
```

| Field | Type | Meaning |
|---|---|---|
| `channel_id` | string | YouTube channel ID, starting with `UC` |
| `name` | string | Channel name |
| `url` | string | Channel address on YouTube |
| `thumbnail` | string or null | Channel picture |
| `last_checked` | time or null | When the server last checked this channel |

## GET /channels/info

Give the `channel` parameter in any of these forms:

| Form | Example |
|---|---|
| Link | `https://www.youtube.com/@ExampleNews` |
| Handle | `@ExampleNews` |
| Full name | `Example News` (capital letters and spaces do not matter) |
| Channel ID | `UCxxxxxxxxxxxxxxxxxxxxxx` |

A link must be URL-encoded. With `curl`, `-G --data-urlencode` does it for you:

```bash
curl -G -H "X-API-Key: YOUR_API_KEY" --data-urlencode "channel=https://www.youtube.com/@ChannelHandle" \
  "https://YOUR-LIVE-SERVER/api/v1/channels/info"
```

It answers `404` if the channel is not in your list. The answer has the channel fields above, and:

| Field | Type | Meaning |
|---|---|---|
| `subscriber_text` | string or null | Subscribers as YouTube words it, for example `1.2M subscribers` |
| `live_count` | number | Streams live now |
| `upcoming_count` | number | Scheduled streams |
| `ended_count` | number | Ended streams the server holds (recent ones, not the full history) |

## POST /channels

Send JSON with one field, `url`: a channel link, `@handle` or `UC...` ID.

```json
{ "url": "https://www.youtube.com/@ChannelHandle" }
```

The answer is `201` with the channel object. The stream list is available at once; start times,
views and likes of live and upcoming streams follow over the next minutes.

Your provider sets how many channels you may have. You can try up to 20 additions an hour.

## DELETE /channels/{channel_id}

Give the `UC...` ID or the `@handle`. The answer is `204` with no body.

```bash
curl -X DELETE -H "X-API-Key: YOUR_API_KEY" "https://YOUR-LIVE-SERVER/api/v1/channels/@ChannelHandle"
```

## GET /streams

All parameters are optional.

| Parameter | Values | Default | Meaning |
|---|---|---|---|
| `status` | `LIVE`, `UPCOMING`, `ENDED`, `UNKNOWN` | all | Only streams with this status |
| `channel` | link, `@handle`, full name or `UC...` ID | all | Only this channel |
| `limit` | 1 to 200 | 50 | Streams per page |
| `offset` | 0 or more | 0 | Streams to skip |

The answer:

| Field | Type | Meaning |
|---|---|---|
| `data` | array | Stream objects for this page |
| `total` | number | Streams that match, across all pages |
| `limit` | number | The limit used |
| `offset` | number | The offset used |

Order: live streams first (most viewers first), then upcoming (earliest first), then ended (most
recent first), then unknown. To read every page, add `limit` to `offset` until `offset` reaches
`total`.

## GET /streams/{video_id}

Returns one stream object, or `404` if the video is not from one of your channels.

## The stream object

| Field | Type | Meaning |
|---|---|---|
| `video_id` | string | YouTube video ID |
| `url` | string | Watch page on YouTube |
| `title` | string | Stream title |
| `thumbnail` | string or null | Preview picture |
| `channel_id` | string | Channel the stream belongs to |
| `channel_name` | string | Channel name |
| `status` | string | `LIVE`, `UPCOMING`, `ENDED` or `UNKNOWN` |
| `concurrent_viewers` | number or null | People watching a live stream. May be rounded by YouTube |
| `view_count` | number or null | Total views, as last read (see below) |
| `like_count` | number or null | Likes, as last read (see below) |
| `scheduled_start` | time or null | Planned start |
| `actual_start` | time or null | When the stream started |
| `ended_at` | time or null | When the stream ended |
| `updated_at` | time | When the server last updated this record |

Times are UTC in ISO 8601 form, for example `2026-12-10T09:30:00Z`.

### Status values

| Status | Meaning |
|---|---|
| `LIVE` | Broadcasting now |
| `UPCOMING` | Scheduled, not started |
| `ENDED` | Finished |
| `UNKNOWN` | The status could not be confirmed |

### How current the values are

| Values | How current |
|---|---|
| Status, title, picture, `concurrent_viewers` | Updated each time the channel is checked, normally every few minutes |
| `view_count`, `like_count` | A snapshot, usually from when the server first saw the stream. **Not a running total** |
| Start and end times | Filled in when the server reads the video's page |

### Missing values

`null` means the server does not have the value. Do not show it as `0`. Views, likes and exact
times can stay `null`, especially for streams that had already ended when you added the channel.

## Errors

Errors look like this:

```json
{ "detail": "Missing or invalid API key." }
```

| Code | Cause | What to do |
|---|---|---|
| 401 | The key is missing, wrong or switched off | Check the `X-API-Key` header, then ask your provider |
| 403 | Your channel limit is reached | Remove a channel or ask your provider |
| 404 | Not in your list, or no such YouTube channel | Check the value, or add the channel first |
| 409 | The channel is already in your list | Nothing to do |
| 422 | A value is missing or not allowed | Read `detail` |
| 429 | Too many channel additions | Wait, then try again |
| 502, 503 | YouTube could not be read while adding | Try again later |

## Good practice

- Cache answers on your server for 30 to 60 seconds. Asking more often does not give newer data.
- Check `updated_at` to see how old a record is. It can be older when YouTube limits the server.
- There is no push or webhook feature, and no chat messages.
