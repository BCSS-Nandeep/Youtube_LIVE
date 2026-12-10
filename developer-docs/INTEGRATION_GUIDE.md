# LIVE API: Website integration guide

This guide builds a "Live now" list on your website. First get your server address and API key,
and add at least one channel, as the setup guide describes.

```
Visitor's browser  ->  your server (holds the key)  ->  LIVE API
```

1. Choose one server example, Python or PHP.
2. Add the web page.
3. Open your page and check that your live streams appear.

## Option A: Python server

Needs Python 3 only, with no extra packages. Save as `server.py` next to `index.html`.

```python
import json
import os
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

API = os.environ["LIVE_API_URL"]  # https://YOUR-LIVE-SERVER/api/v1
KEY = os.environ["LIVE_API_KEY"]
cache = {"time": 0.0, "body": b""}


def live_streams():
    if time.time() - cache["time"] > 30:
        request = urllib.request.Request(f"{API}/streams?status=LIVE&limit=24",
                                         headers={"X-API-Key": KEY})
        with urllib.request.urlopen(request, timeout=10) as response:
            cache["body"] = response.read()
        cache["time"] = time.time()
    return cache["body"]


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.path = "/index.html"
            return super().do_GET()
        if self.path != "/live-streams":
            return self.send_error(404)  # never serve other files, such as this one
        try:
            status, body = 200, live_streams()
        except (urllib.error.URLError, TimeoutError):
            status, body = 502, json.dumps({"detail": "Streams are unavailable."}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("127.0.0.1", 8080), Handler).serve_forever()
```

Run it, then open `http://localhost:8080`:

```bash
export LIVE_API_URL="https://YOUR-LIVE-SERVER/api/v1"
export LIVE_API_KEY="YOUR_API_KEY"
python3 server.py
```

This small server is for trying things out. In production, add the same route to your own web
framework.

## Option B: PHP

Save as `live-streams.php`. Set `LIVE_API_URL` and `LIVE_API_KEY` in the server environment. In
the web page, change `fetch("/live-streams")` to `fetch("/live-streams.php")`.

```php
<?php
$context = stream_context_create(['http' => [
    'header'  => 'X-API-Key: ' . getenv('LIVE_API_KEY'),
    'timeout' => 10,
]]);
$body = @file_get_contents(getenv('LIVE_API_URL') . '/streams?status=LIVE&limit=24', false, $context);

header('Content-Type: application/json');
if ($body === false) {
    http_response_code(502);
    echo json_encode(['detail' => 'Streams are unavailable.']);
    exit;
}
echo $body;
```

## The web page

Save as `index.html`. It refreshes every 60 seconds. Titles are added with `textContent`, so text
from YouTube is never run as HTML.

```html
<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Live now</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 24px; }
  #streams { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 16px; }
  #streams img { width: 100%; border-radius: 8px; }
</style>
<h1>Live now</h1>
<p id="message">Loading...</p>
<div id="streams"></div>
<script>
async function load() {
  const message = document.getElementById("message");
  try {
    const response = await fetch("/live-streams");
    if (!response.ok) throw new Error();
    const { data } = await response.json();
    message.textContent = data.length ? "" : "Nothing is live right now.";
    document.getElementById("streams").replaceChildren(...data.map(card));
  } catch {
    message.textContent = "Could not load streams. Trying again soon.";
  }
}

function card(stream) {
  const link = document.createElement("a");
  link.href = stream.url;
  link.target = "_blank";
  link.rel = "noopener";
  const image = document.createElement("img");
  image.src = stream.thumbnail || "";
  image.alt = "";
  const title = document.createElement("h3");
  title.textContent = stream.title;
  const info = document.createElement("p");
  const viewers = stream.concurrent_viewers;
  info.textContent = stream.channel_name +
    (viewers === null ? "" : ` - ${viewers.toLocaleString()} watching`);
  link.append(image, title, info);
  return link;
}

load();
setInterval(load, 60000);
</script>
```

## Playing a stream on your page

Use YouTube's own player with the `video_id`:

```html
<iframe width="640" height="360" src="https://www.youtube.com/embed/VIDEO_ID"
        title="Live stream" referrerpolicy="strict-origin-when-cross-origin"
        allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
```

Some owners do not allow playback on other websites. Always offer a link to `url` as well.
Embedded players and the use of YouTube content are subject to YouTube's Terms of Service.

## Checklist before going live

- The API key is only on your server, not in page code or a public repository.
- Your server caches responses for at least 30 seconds.
- Your page still works when the API is unreachable.
- Missing (`null`) values are hidden, not shown as zero.
