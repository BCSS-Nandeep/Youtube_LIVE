# LIVE API: Setup guide

The LIVE API tells your website or app which YouTube streams are live, upcoming or ended on the
channels you choose. You send HTTPS requests and get JSON back. You do not need a Google account
or a YouTube API key.

## Before you start

Your provider gives you two things:

| You need | What it looks like |
|---|---|
| Server address | `https://YOUR-LIVE-SERVER` |
| API key | A long string of letters and numbers. Keep it secret |

Every request goes to `https://YOUR-LIVE-SERVER/api/v1/...` with your key in the `X-API-Key`
header. Your key sees only your own channels.

## Step 1: Save your settings

Run these in a terminal (macOS or Linux), with your own values. The later steps use them.

```bash
export LIVE_API_URL="https://YOUR-LIVE-SERVER/api/v1"
export LIVE_API_KEY="YOUR_API_KEY"
```

## Step 2: Check your key

```bash
curl -H "X-API-Key: $LIVE_API_KEY" "$LIVE_API_URL/channels"
```

A new account answers `[]`, an empty list. `401` means the key is wrong or has been switched off.

## Step 3: Add your channels

Add each channel once, by link, `@handle` or channel ID:

```bash
curl -X POST -H "X-API-Key: $LIVE_API_KEY" -H "Content-Type: application/json" \
  -d '{"url": "https://www.youtube.com/@ChannelHandle"}' "$LIVE_API_URL/channels"
```

The answer is the channel, with status `201`. Its stream list is available at once.

## Step 4: Read your live streams

```bash
curl -H "X-API-Key: $LIVE_API_KEY" "$LIVE_API_URL/streams?status=LIVE&limit=5"
```

```json
{
  "data": [
    {
      "video_id": "abc123XYZ_0",
      "url": "https://www.youtube.com/watch?v=abc123XYZ_0",
      "title": "Example evening news, live",
      "thumbnail": "https://i.ytimg.com/vi/abc123XYZ_0/hqdefault.jpg",
      "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx",
      "channel_name": "Example News",
      "status": "LIVE",
      "concurrent_viewers": 5300,
      "view_count": 48211,
      "like_count": 912,
      "scheduled_start": null,
      "actual_start": "2026-12-10T09:30:00Z",
      "ended_at": null,
      "updated_at": "2026-12-10T10:02:14Z"
    }
  ],
  "total": 1,
  "limit": 5,
  "offset": 0
}
```

## Step 5: Show them on your website

**Call the API from your server, never from code that runs in your visitor's browser.** Anyone can
read a key placed in page code, and a browser on your website's address cannot call the API
directly. [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) has complete, working examples.

## If something does not work

| What you see | Cause and fix |
|---|---|
| Requests fail or data looks old | Open `https://YOUR-LIVE-SERVER/api/v1/health`. With your key it also shows your account |
| `401 Missing or invalid API key` | Check the `X-API-Key` header. Ask your provider whether the key is active |
| `403` when adding a channel | You have reached your channel limit. Remove one or ask your provider |
| `404` for a channel | It is not in your list yet. Add it first (step 3) |
| `409` when adding | The channel is already in your list. Nothing to do |
| A channel has no streams | It may have no streams on its YouTube "Live" tab |
| A value is `null` | The server does not have it. See "Missing values" in the reference |
| The browser reports a CORS error | You are calling the API from page code. Call it from your server |

## Files in this folder

| File | Use it for |
|---|---|
| [README.md](README.md) | This setup guide |
| [API_REFERENCE.md](API_REFERENCE.md) | Every endpoint, field and error |
| [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) | Adding live streams to a website, with code |
| [openapi.json](openapi.json) | Import into Postman, Insomnia or Swagger, or generate a client |
| [LIVE-API-Developer-Guide.docx](LIVE-API-Developer-Guide.docx) | The three guides in one Word document |
