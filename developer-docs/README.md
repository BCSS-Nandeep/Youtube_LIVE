# LIVE API: Getting started

The LIVE API lets your website show which YouTube streams are live, upcoming or ended on the
channels that a LIVE server monitors. It is a read-only JSON API over HTTPS.

## What you need

| Item | Value |
|---|---|
| Base URL | `https://YOUR-LIVE-SERVER/api/v1` (your API provider gives you the real address) |
| API key | Issued by your API provider |
| Header | `X-API-Key: YOUR_API_KEY` on every request |

## Your first request

```bash
curl -H "X-API-Key: YOUR_API_KEY" "https://YOUR-LIVE-SERVER/api/v1/streams?status=LIVE&limit=5"
```

The answer is a page of streams, the most watched first:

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

## Keep your key secret

**Call the API from your server, never from code that runs in the visitor's browser.** Anyone can
read a key placed in page JavaScript. The API also sends no CORS headers, so a browser on another
domain cannot call it directly. [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) shows the pattern:
your page asks your server, and your server asks the API.

## Files in this folder

| File | Use it for |
|---|---|
| [README.md](README.md) | This quick start |
| [API_REFERENCE.md](API_REFERENCE.md) | Every endpoint, parameter, field and error |
| [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) | Adding live streams to a website, with code |
| [openapi.json](openapi.json) | Import into Postman, Insomnia or Swagger, or generate a client |
| [LIVE-API-Developer-Guide.docx](LIVE-API-Developer-Guide.docx) | The three guides in one Word document |
