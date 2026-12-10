"""Decide whether a stream is LIVE, UPCOMING, ENDED or UNKNOWN from real metadata."""
import re

from app.services.stream_extractor import ListedStream, VideoDetails

LIVE, UPCOMING, ENDED, UNKNOWN = "LIVE", "UPCOMING", "ENDED", "UNKNOWN"
STATUSES = (LIVE, UPCOMING, ENDED, UNKNOWN)

_COUNT = re.compile(r"^([\d.,]+)\s*([KMB]?)\s+watching$", re.IGNORECASE)
_MULTIPLIER = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}


def classify_listing(stream: ListedStream) -> str:
    texts = [t.lower() for t in stream.metadata]
    badge_texts = [text.lower() for _, text in stream.badges]
    # Upcoming is tested first so a scheduled stream can never be reported as live.
    if "upcoming" in badge_texts or any(
        t.startswith(("scheduled for", "premieres")) or t.endswith(" waiting") for t in texts
    ):
        return UPCOMING
    if any(style.endswith("_LIVE") for style, _ in stream.badges):
        return LIVE
    if any(t.startswith("streamed") for t in texts):
        return ENDED
    return UNKNOWN


def classify_details(details: VideoDetails) -> str:
    """Watch page data is more precise than the listing and takes precedence."""
    if details.is_upcoming and not details.is_live_now:
        return UPCOMING
    if details.is_live_now:
        return LIVE
    if details.end or (details.is_live_content and details.start and details.playability == "OK"):
        return ENDED
    return UNKNOWN


def viewer_count(stream: ListedStream) -> tuple[int | None, str | None]:
    """Concurrent viewers from the listing ('5.3K watching'). The number is YouTube's rounding."""
    for text in stream.metadata:
        match = _COUNT.match(text)
        if match:
            try:
                number = float(match.group(1).replace(",", ""))
            except ValueError:
                continue
            return int(round(number * _MULTIPLIER[match.group(2).upper()])), text
    return None, None


def schedule_label(stream: ListedStream) -> str | None:
    for text in stream.metadata:
        if text.lower().startswith(("scheduled for", "premieres", "streamed")):
            return text
    return None
