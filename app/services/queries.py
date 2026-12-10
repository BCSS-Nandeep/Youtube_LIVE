"""Read-only database queries shared by the pages and the API."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Channel, Stream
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
                 channel_pk: int | None = None, q: str | None = None) -> list[Stream]:
    query = select(Stream).join(Channel).options(selectinload(Stream.channel))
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


def list_channels(session: Session) -> list[Channel]:
    return list(session.scalars(select(Channel).order_by(func.lower(Channel.name))))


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
