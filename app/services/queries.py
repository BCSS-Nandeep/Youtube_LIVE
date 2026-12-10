"""Read-only database queries shared by the pages and the API."""
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Channel, ClientChannel, Stream
from app.services.channel_resolver import InvalidChannelURL, channel_path
from app.services.stream_classifier import ENDED, LIVE, UPCOMING

RECENT_SECONDS = 7 * 86400


def _recency(stream: Stream, now) -> float:
    """Age in seconds of an ended stream, for ordering. Unknown ages sort last."""
    if stream.ended_at:
        return (now - stream.ended_at).total_seconds()
    if stream.approx_age_seconds is not None:
        return stream.approx_age_seconds
    return float("inf")


def list_streams(session: Session, now, status: str | None = None,
                 channel_pk: int | None = None, q: str | None = None,
                 client_id: int | None = None) -> list[Stream]:
    query = select(Stream).join(Channel).options(selectinload(Stream.channel))
    if client_id is not None:
        query = query.where(Stream.channel_pk.in_(_followed_by(client_id)))
    if status:
        query = query.where(Stream.status == status)
    if channel_pk is not None:
        query = query.where(Stream.channel_pk == channel_pk)
    if q:
        query = query.where(Stream.title.icontains(q, autoescape=True)
                            | Channel.name.icontains(q, autoescape=True))
    streams = list(session.scalars(query))

    def order(stream: Stream):
        if stream.status == LIVE:
            return (0, -(stream.viewer_count or 0))
        if stream.status == UPCOMING:
            return (1, stream.scheduled_start.timestamp() if stream.scheduled_start else float("inf"))
        if stream.status == ENDED:
            return (2, _recency(stream, now))
        return (3, 0)

    return sorted(streams, key=order)


def _followed_by(client_id: int):
    return select(ClientChannel.channel_pk).where(ClientChannel.client_id == client_id)


def list_channels(session: Session, client_id: int | None = None) -> list[Channel]:
    query = select(Channel).order_by(func.lower(Channel.name))
    if client_id is not None:
        query = query.where(Channel.id.in_(_followed_by(client_id)))
    return list(session.scalars(query))


def summary(channels: list[Channel], streams: list[Stream], now) -> dict:
    checked = [c.last_checked for c in channels if c.last_checked]
    return {
        "channels": len(channels),
        "live": sum(s.status == LIVE for s in streams),
        "upcoming": sum(s.status == UPCOMING for s in streams),
        "recently_ended": sum(s.status == ENDED and _recency(s, now) <= RECENT_SECONDS
                              for s in streams),
        "last_refresh": max(checked, default=None),
        "errors": [c for c in channels if c.last_status in ("error", "partial")],
        "truncated": sum(c.has_more for c in channels),
    }


def _path(value: str) -> str | None:
    try:
        return channel_path(value).casefold()
    except InvalidChannelURL:
        return None


def _plain(name: str) -> str:
    return re.sub(r"[\s'\u2019@]+", "", name).casefold()


def find_channel(session: Session, value: str, client_id: int | None = None) -> Channel | None:
    """A held channel given as a link, @handle, name or UC... ID.

    Looks only at stored channels (the client's own, when one is given), never at YouTube.
    """
    channels = list_channels(session, client_id)
    text = value.strip()
    path = _path(text)
    for channel in channels:
        if text == channel.channel_id or (path and path in (
                f"/channel/{channel.channel_id}".casefold(), _path(channel.url))):
            return channel
    # By name, which also covers a handle that differs from the stored link. Links never match names.
    if "/" in text:
        return None
    named = [c for c in channels if _plain(c.name) == _plain(text)]
    return named[0] if len(named) == 1 else None
