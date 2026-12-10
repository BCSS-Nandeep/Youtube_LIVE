# LIVE API: Reference

Base URL: `https://YOUR-LIVE-SERVER/api/v1`

All endpoints use `GET`, return JSON, and need the header `X-API-Key: YOUR_API_KEY`.

## Endpoints

| Endpoint | Returns |
|---|---|
| `GET /channels` | All monitored channels, sorted by name |
| `GET /streams` | A page of streams |
| `GET /streams/{video_id}` | One stream |

The API cannot add or remove channels. Ask your provider if you need another channel.

## GET /channels

Returns a JSON array of channel objects.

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

## GET /streams

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `status` | `LIVE`, `UPCOMING`, `ENDED` or `UNKNOWN` | all | Only streams with this status |
| `channel_id` | string, up to 32 characters | all | Only this channel (the `UC...` ID) |
| `limit` | number from 1 to 200 | 50 | Streams per page |
| `offset` | number, 0 or more | 0 | Streams to skip |

Response:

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

Returns one stream object, or `404` if the server does not hold that video.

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
| `concurrent_viewers` | number or null | People watching now. Live streams only; may be rounded by YouTube |
| `view_count` | number or null | Total views |
| `like_count` | number or null | Likes |
| `scheduled_start` | time or null | Planned start |
| `actual_start` | time or null | When the stream started |
| `ended_at` | time or null | When the stream ended |
| `updated_at` | time | When the server last updated this record |

Times are UTC in ISO 8601 form, for example `2026-12-10T09:30:00Z`.

### Missing values

`null` means the server does not have the value. Do not show it as `0`. `view_count`,
`like_count` and the exact times are filled in only after the server has read that video's page,
so they can be `null` for a while, or stay `null`.

### Status values

| Status | Meaning |
|---|---|
| `LIVE` | Broadcasting now |
| `UPCOMING` | Scheduled, not started |
| `ENDED` | Finished |
| `UNKNOWN` | The status could not be confirmed |

## Errors

Errors have this form:

```json
{ "detail": "Missing or invalid API key." }
```

| Code | Cause | What to do |
|---|---|---|
| 401 | The key is missing or wrong | Check the `X-API-Key` header |
| 404 | Unknown video | Remove it from your page |
| 422 | A parameter is not allowed | Read `detail`, which is a list naming the parameter |
| 503 | The API is switched off on the server | Contact your provider |

## Freshness and limits

- The API serves data the server has already collected. Calling it more often does not make the
  data newer.
- Channels are checked in turn, normally every few minutes. Check `updated_at` to see the age of a
  record. If YouTube limits the server, data can be older.
- Cache responses on your server for 30 to 60 seconds. There is no push or webhook feature.
- Only recent streams of each channel are held, not the full history.
