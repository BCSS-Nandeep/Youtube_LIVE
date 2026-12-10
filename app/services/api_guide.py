"""What the API Docs page shows. A test checks this matches the real /api/v1 routes."""

_STREAM = {
    "video_id": "abc123XYZ_0", "url": "https://www.youtube.com/watch?v=abc123XYZ_0",
    "title": "Example evening news, live",
    "thumbnail": "https://i.ytimg.com/vi/abc123XYZ_0/hqdefault.jpg",
    "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx", "channel_name": "Example News", "status": "LIVE",
    "concurrent_viewers": 5300, "view_count": 48211, "like_count": 912, "scheduled_start": None,
    "actual_start": "2026-12-10T09:30:00Z", "ended_at": None, "updated_at": "2026-12-10T10:02:14Z",
}
_CHANNEL = {
    "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx", "name": "Example News",
    "url": "https://www.youtube.com/@ExampleNews",
    "thumbnail": "https://yt3.googleusercontent.com/example", "last_checked": "2026-12-10T10:01:55Z",
}


def _param(name, where, text, required=False, example="", options=()):
    return {"name": name, "in": where, "text": text, "required": required,
            "example": example, "options": list(options)}


ENDPOINTS = [
    {
        "id": "health", "group": "Server", "method": "GET", "path": "/health", "title": "Health check",
        "text": "Whether the server is working, with a greeting. Needs no API key; send your key to "
                "also see your account. status is ok, degraded (YouTube access is paused, so data "
                "may be old) or down (answered with 503).",
        "params": [], "code": 200,
        "example": {"message": "Hello Acme Media! The LIVE API is working.",
                    "client": {"name": "Acme Media", "channels_used": 3, "max_channels": 10},
                    "status": "ok", "database": "ok", "youtube": "ok",
                    "last_check": "2026-12-10T10:01:55Z", "time": "2026-12-10T10:02:30Z"},
        "errors": [(503, "The server cannot read its database")],
    },
    {
        "id": "list-channels", "group": "Channels", "method": "GET", "path": "/channels", "title": "List channels",
        "text": "Your channels, sorted by name. A new account has an empty list.", "params": [], "code": 200, "example": [_CHANNEL],
        "errors": [(401, "Missing or invalid API key")],
    },
    {
        "id": "get-channel", "group": "Channels", "method": "GET", "path": "/channels/info",
        "title": "Get channel info",
        "text": "One channel from your list, asked for by link, @handle, full name or ID, with its "
                "subscriber text and how many of its recent streams are live, upcoming and ended.",
        "params": [_param("channel", "query", "Channel link, @handle, name or UC... ID", True,
                          "https://www.youtube.com/@ExampleNews")],
        "code": 200,
        "example": {**_CHANNEL, "subscriber_text": "1.2M subscribers", "live_count": 2,
                    "upcoming_count": 1, "ended_count": 27},
        "errors": [(401, "Missing or invalid API key"), (404, "Not in your list")],
    },
    {
        "id": "add-channel", "group": "Channels", "method": "POST", "path": "/channels", "title": "Add a channel",
        "text": "Adds a YouTube channel to your list. Its stream list is available at once; start "
                "times, views and likes of live and upcoming streams follow within minutes. You can "
                "try up to 20 additions an hour.",
        "params": [_param("url", "body", "Channel URL, @handle or UC... ID", True, "@ChannelHandle")],
        "code": 201, "example": _CHANNEL,
        "errors": [(401, "Missing or invalid API key"), (403, "Your channel limit is reached"),
                   (404, "No such YouTube channel"), (409, "Already in your list"),
                   (422, "The value is not allowed"), (429, "Too many additions"),
                   (502, "YouTube could not be read"), (503, "Adding is paused")],
    },
    {
        "id": "remove-channel", "group": "Channels", "method": "DELETE", "path": "/channels/{channel_id}",
        "title": "Remove a channel", "text": "Removes a channel from your list.",
        "params": [_param("channel_id", "path", "The UC... channel ID or @handle", True)],
        "code": 204, "example": None,
        "errors": [(401, "Missing or invalid API key"), (404, "Not in your list")],
    },
    {
        "id": "list-streams", "group": "Streams", "method": "GET", "path": "/streams", "title": "List streams",
        "text": "Streams from your channels: live first (most viewers first), then upcoming, then "
                "ended. Views and likes are a snapshot, not a running total.",
        "params": [
            _param("status", "query", "Only this status", options=("LIVE", "UPCOMING", "ENDED", "UNKNOWN")),
            _param("channel", "query", "Only this channel: link, @handle, name or UC... ID"),
            _param("limit", "query", "Streams per page, 1 to 200", example="10"),
            _param("offset", "query", "Streams to skip"),
        ],
        "code": 200, "example": {"data": [_STREAM], "total": 1, "limit": 10, "offset": 0},
        "errors": [(401, "Missing or invalid API key"), (422, "A parameter is not allowed")],
    },
    {
        "id": "get-stream", "group": "Streams", "method": "GET", "path": "/streams/{video_id}", "title": "Get one stream",
        "text": "One stream from your channels.",
        "params": [_param("video_id", "path", "YouTube video ID", True)],
        "code": 200, "example": _STREAM,
        "errors": [(401, "Missing or invalid API key"), (404, "Not from one of your channels")],
    },
]
