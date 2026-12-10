"""Turn channel and watch page HTML into plain data objects.

Missing values stay None. Nothing is inferred that the page does not say.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime

from app.services.youtube_page import (AccessBlocked, PageFormatError, initial_data,
                                       player_response)
from app.utils.timeutil import parse_iso

VIDEO_ID = re.compile(r"[0-9A-Za-z_-]{11}")


@dataclass
class ListedStream:
    video_id: str
    title: str
    thumbnail: str | None
    badges: list[tuple[str, str]]  # (style, text)
    metadata: list[str]


@dataclass
class ChannelPage:
    channel_id: str
    name: str
    thumbnail: str | None
    has_streams_tab: bool
    streams: list[ListedStream] = field(default_factory=list)
    has_more: bool = False
    unreadable_items: int = 0


@dataclass
class VideoDetails:
    video_id: str
    title: str | None
    is_live_content: bool
    is_live_now: bool
    is_upcoming: bool
    start: datetime | None
    end: datetime | None
    playability: str | None
    embeddable: bool | None
    chat_available: bool
    view_count: int | None = None
    like_count: int | None = None
    watching: int | None = None  # concurrent viewers, only while live
    waiting: int | None = None   # people waiting, only before the start
    subscriber_text: str | None = None
    published_at: datetime | None = None
    is_vertical: bool | None = None  # taller than wide
    dvr_enabled: bool | None = None  # can viewers rewind? only meaningful while live


def _walk(node, key: str):
    """Yield every value stored under ``key`` anywhere inside ``node``."""
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            else:
                yield from _walk(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value, key)


def _largest(sources: list | None) -> str | None:
    if not sources:
        return None
    url = max(sources, key=lambda s: s.get("width", 0)).get("url")
    if url and url.startswith("//"):
        url = "https:" + url
    return url if url and url.startswith("https://") else None


def _listed_stream(lockup: dict) -> ListedStream | None:
    video_id = lockup.get("contentId", "")
    meta = lockup.get("metadata", {}).get("lockupMetadataViewModel", {})
    title = meta.get("title", {}).get("content")
    if not VIDEO_ID.fullmatch(video_id) or not title:
        return None
    image = lockup.get("contentImage", {}).get("thumbnailViewModel", {})
    badges = [(b.get("badgeStyle", ""), b.get("text", ""))
              for b in _walk(image, "thumbnailBadgeViewModel")]
    texts = []
    for rows in _walk(meta.get("metadata", {}), "metadataRows"):
        for row in rows:
            for part in row.get("metadataParts", []):
                content = part.get("text", {}).get("content")
                if content:
                    texts.append(content.replace(" ", " ").replace("\xa0", " "))
    return ListedStream(video_id, title, _largest(image.get("image", {}).get("sources")),
                        badges, texts)


def parse_channel_page(html: str) -> ChannelPage:
    data = initial_data(html)
    if not data:
        raise PageFormatError("YouTube's page did not contain readable channel data.")
    meta = data.get("metadata", {}).get("channelMetadataRenderer", {})
    if not meta.get("externalId") or not meta.get("title"):
        raise PageFormatError("This page does not look like a YouTube channel.")
    page = ChannelPage(
        channel_id=meta["externalId"],
        name=meta["title"],
        thumbnail=_largest(meta.get("avatar", {}).get("thumbnails")),
        has_streams_tab=False,
    )

    # Without a Live tab YouTube serves the Home tab instead, whose videos are not streams.
    for tab in _walk(data, "tabRenderer"):
        path = tab.get("endpoint", {}).get("commandMetadata", {}) \
                  .get("webCommandMetadata", {}).get("url", "")
        if tab.get("selected") and path.split("?")[0].endswith("/streams"):
            break
    else:
        return page

    page.has_streams_tab = True
    content = tab.get("content", {})
    grid = content.get("richGridRenderer")
    if grid is None:
        raise PageFormatError("The Live tab uses a layout this app does not recognise.")
    for entry in grid.get("contents", []):
        if "continuationItemRenderer" in entry:
            page.has_more = True
            continue
        item = entry.get("richItemRenderer", {}).get("content")
        if item is None:
            continue
        stream = _listed_stream(item.get("lockupViewModel", {}))
        if stream:
            page.streams.append(stream)
        else:
            page.unreadable_items += 1
    if page.unreadable_items and not page.streams:
        raise PageFormatError("The Live tab uses a layout this app does not recognise.")
    return page


def _number(value) -> int | None:
    return int(value) if isinstance(value, str) and value.isdigit() else None


def parse_watch_page(html: str, video_id: str) -> VideoDetails:
    player = player_response(html)
    if not player:
        raise PageFormatError("YouTube's video page did not contain readable data.")
    playability = player.get("playabilityStatus", {})
    details = player.get("videoDetails", {})
    if "not a bot" in (playability.get("reason") or ""):
        raise AccessBlocked("YouTube asked to confirm this is not a bot.")
    if details.get("videoId") != video_id:
        reason = playability.get("reason") or "details are unavailable"
        raise PageFormatError(f"Video details not readable: {reason}")
    micro = player.get("microformat", {}).get("playerMicroformatRenderer", {})
    broadcast = micro.get("liveBroadcastDetails", {})
    data = initial_data(html) or {}
    chat = data.get("contents", {}).get("twoColumnWatchNextResults", {}) \
               .get("conversationBar", {})
    is_upcoming = bool(details.get("isUpcoming"))
    counter = next(_walk(data, "videoViewCountRenderer"), {})
    current = _number(counter.get("originalViewCount")) if counter.get("isLive") else None
    subscribers = next(_walk(data, "subscriberCountText"), {})
    media = player.get("streamingData", {})
    sizes = [(f["width"], f["height"]) for f in media.get("adaptiveFormats", []) + media.get("formats", [])
             if f.get("width") and f.get("height")]
    return VideoDetails(
        is_vertical=max(sizes)[1] > max(sizes)[0] if sizes else None,
        published_at=parse_iso(micro.get("publishDate")),
        dvr_enabled=bool(details.get("isLiveDvrEnabled")) if broadcast.get("isLiveNow") else None,
        view_count=None if is_upcoming else _number(details.get("viewCount")),
        like_count=_number(micro.get("likeCount")),
        watching=current if broadcast.get("isLiveNow") else None,
        waiting=current if is_upcoming else None,
        subscriber_text=subscribers.get("simpleText"),
        video_id=video_id,
        title=details.get("title"),
        is_live_content=bool(details.get("isLiveContent")),
        is_live_now=bool(broadcast.get("isLiveNow")),
        is_upcoming=is_upcoming,
        start=parse_iso(broadcast.get("startTimestamp")),
        end=parse_iso(broadcast.get("endTimestamp")),
        playability=playability.get("status"),
        embeddable=playability.get("playableInEmbed"),
        chat_available="liveChatRenderer" in chat,
    )
