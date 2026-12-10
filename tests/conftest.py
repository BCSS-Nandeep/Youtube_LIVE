import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from app import config
from app.config import Settings

# Importing app.main builds the default app; keep it away from the real database.
config.settings = replace(config.settings, database_url="sqlite://", background_refresh=False)

CHANNEL_ID = "UC" + "a" * 22


def lockup(video_id, title="A stream", metadata=(), badges=()):
    """Mirrors the lockupViewModel shape seen on real /streams pages (Dec 2026)."""
    return {"richItemRenderer": {"content": {"lockupViewModel": {
        "contentId": video_id,
        "contentImage": {"thumbnailViewModel": {
            "image": {"sources": [{"url": f"https://i.ytimg.com/vi/{video_id}/hq.jpg", "width": 360}]},
            "overlays": [{"thumbnailBottomOverlayViewModel": {"badges": [
                {"thumbnailBadgeViewModel": {"badgeStyle": style, "text": text}}
                for style, text in badges]}}],
        }},
        "metadata": {"lockupMetadataViewModel": {
            "title": {"content": title},
            "metadata": {"contentMetadataViewModel": {"metadataRows": [
                {"metadataParts": [{"text": {"content": t}} for t in metadata]}]}},
        }},
    }}}}


def live(video_id, watching="5.3K watching"):
    return lockup(video_id, "Live one", [watching], [("THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE", "LIVE")])


def upcoming(video_id):
    return lockup(video_id, "Soon", ["3 waiting", "Scheduled for 12/10/26, 1:00 AM"],
                  [("THUMBNAIL_OVERLAY_BADGE_STYLE_DEFAULT", "Upcoming")])


def ended(video_id):
    return lockup(video_id, "Old", ["820K", "Streamed 2d ago"],
                  [("THUMBNAIL_OVERLAY_BADGE_STYLE_DEFAULT", "48:22")])


def channel_html(items, selected="streams", name="Test Channel", as_json_tag=False,
                 channel_id=CHANNEL_ID):
    tabs = [{"tabRenderer": {
        "title": title, "selected": path == selected,
        "endpoint": {"commandMetadata": {"webCommandMetadata": {"url": f"/@test/{path}"}}},
        "content": {"richGridRenderer": {"contents": items}} if path == selected else {},
    }} for title, path in (("Home", "featured"), ("Live", "streams"))]
    data = {
        "metadata": {"channelMetadataRenderer": {"externalId": channel_id, "title": name}},
        "contents": {"twoColumnBrowseResultsRenderer": {"tabs": tabs}},
    }
    if as_json_tag:
        return f'<script type="application/json" id="yt-initial-data">{json.dumps(data)}</script>'
    return f"<script>var ytInitialData = {json.dumps(data)};</script>"


def watch_html(video_id, live_now=False, is_upcoming=False, start=None, end=None,
               embeddable=True, chat=True, likes=None, views=None, watching=None, dvr=False, size=None):
    broadcast = {"isLiveNow": live_now}
    if start:
        broadcast["startTimestamp"] = start
    if end:
        broadcast["endTimestamp"] = end
    player = {
        "playabilityStatus": {"status": "LIVE_STREAM_OFFLINE" if is_upcoming else "OK",
                              "playableInEmbed": embeddable},
        "videoDetails": {"videoId": video_id, "title": f"Title {video_id}",
                         "isLiveContent": True, "isUpcoming": is_upcoming},
        "microformat": {"playerMicroformatRenderer": {"liveBroadcastDetails": broadcast}},
    }
    bar = {"liveChatRenderer": {}} if chat else {}
    if likes is not None:
        player["microformat"]["playerMicroformatRenderer"]["likeCount"] = str(likes)
    if views is not None:
        player["videoDetails"]["viewCount"] = str(views)
    player["microformat"]["playerMicroformatRenderer"]["publishDate"] = "2026-12-09T13:16:14-08:00"
    if size:
        player["streamingData"] = {"adaptiveFormats": [{"width": size[0], "height": size[1]}]}
    if dvr:
        player["videoDetails"]["isLiveDvrEnabled"] = True
    data = {"contents": {"twoColumnWatchNextResults": {"conversationBar": bar}}}
    if watching is not None:
        data["videoViewCountRenderer"] = {"isLive": True, "originalViewCount": str(watching)}
    return (f"<script>var ytInitialPlayerResponse = {json.dumps(player)};</script>"
            f"<script>var ytInitialData = {json.dumps(data)};</script>")


class FakeFetcher:
    """Serves canned pages; set a value to an exception to make that URL fail."""

    def __init__(self):
        self.pages = {}
        self.requested = []

    def get(self, url):
        from app.services.youtube_page import PageNotFound
        self.requested.append(url)
        key = "streams" if url.endswith("/streams") else url.split("v=")[-1]
        page = self.pages.get(key, PageNotFound("YouTube has no page at that address."))
        if isinstance(page, Exception):
            raise page
        return page

    def blocked_seconds(self):
        return 0


def browser(app, address="127.0.0.1", host="localhost"):
    """A test client that looks like a browser on the given computer."""
    return TestClient(app, base_url=f"http://{host}", client=(address, 50000))


@pytest.fixture
def fetcher():
    return FakeFetcher()


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path}/t.db", background_refresh=False,
                    refresh_interval=600, request_delay=1, request_timeout=5,
                    max_detail_requests=10, manual_refresh_cooldown=0, user_agent="test")
