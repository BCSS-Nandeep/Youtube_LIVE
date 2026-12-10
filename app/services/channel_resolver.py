"""Validate channel input and turn it into a canonical /streams URL."""
import re
from urllib.parse import quote, unquote, urlparse

from app.services.youtube_page import YOUTUBE

ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{22}")
HANDLE = re.compile(r"@[\w.\-·]{3,100}")
LEGACY_NAME = re.compile(r"[\w.\-]{1,100}")


class InvalidChannelURL(ValueError):
    pass


def name_to_handle(value: str) -> str | None:
    """'Sky News' -> '@SkyNews' when the input is a plain name rather than a URL or ID.

    This is a guess at the handle: YouTube's search page is closed to automated tools.
    """
    text = (value or "").strip()
    if (not text or text.startswith("@") or "/" in text or CHANNEL_ID.fullmatch(text)
            or re.search(r"youtube\.com|youtu\.be", text, re.IGNORECASE)):
        return None
    handle = "@" + re.sub(r"[\s'\u2019]+", "", text)
    return handle if HANDLE.fullmatch(handle) else None


def channel_path(value: str) -> str:
    """Return the channel's path ('/@name', '/channel/UC...', '/c/x', '/user/x').

    The request URL is always rebuilt from this, so arbitrary hosts are never fetched.
    """
    text = (value or "").strip()
    if not text:
        raise InvalidChannelURL("Enter a channel URL.")
    handle = text if HANDLE.fullmatch(text) else name_to_handle(text)
    if handle:
        return "/" + quote(handle, safe="@")
    if CHANNEL_ID.fullmatch(text):
        return f"/channel/{text}"
    if "://" not in text:
        text = "https://" + text
    try:
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
    except ValueError as error:
        raise InvalidChannelURL("That is not a valid URL.") from error
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HOSTS:
        raise InvalidChannelURL("Only youtube.com channel URLs are supported.")

    parts = [unquote(p) for p in parsed.path.split("/") if p]
    if parts:
        first = parts[0]
        if HANDLE.fullmatch(first):
            return "/" + quote(first, safe="@")
        if len(parts) > 1:
            if first == "channel" and CHANNEL_ID.fullmatch(parts[1]):
                return f"/channel/{parts[1]}"
            if first in {"c", "user"} and LEGACY_NAME.fullmatch(parts[1]):
                return f"/{first}/{quote(parts[1])}"
    raise InvalidChannelURL(
        "Not a channel. Enter its name, @handle or channel URL."
    )


def channel_url(path: str) -> str:
    return YOUTUBE + path


def streams_url(path: str) -> str:
    return f"{YOUTUBE}{path}/streams"
