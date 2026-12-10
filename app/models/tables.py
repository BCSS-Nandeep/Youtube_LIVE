from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.timeutil import utcnow


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(500))
    thumbnail: Mapped[str | None] = mapped_column(Text)
    date_added: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    needs_refresh: Mapped[bool] = mapped_column(Boolean, default=True)
    # Outcome of the latest check: ok | partial | error
    last_status: Mapped[str | None] = mapped_column(String(16))
    last_message: Mapped[str | None] = mapped_column(Text)
    has_more: Mapped[bool] = mapped_column(Boolean, default=False)
    # True when only API clients follow it, so it goes when the last of them removes it.
    client_only: Mapped[bool | None] = mapped_column(Boolean)

    streams: Mapped[list["Stream"]] = relationship(
        back_populates="channel", cascade="all, delete-orphan", passive_deletes=True
    )


class Stream(Base):
    __tablename__ = "streams"

    video_id: Mapped[str] = mapped_column(String(11), primary_key=True)
    channel_pk: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Text)
    thumbnail: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), index=True)
    viewer_count: Mapped[int | None] = mapped_column(Integer)
    viewer_text: Mapped[str | None] = mapped_column(String(80))
    # Engagement figures from the watch page. None means YouTube did not publish it.
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    like_count: Mapped[int | None] = mapped_column(BigInteger)
    subscriber_text: Mapped[str | None] = mapped_column(String(80))
    # Text exactly as YouTube's listing showed it ("Streamed 2d ago", "Scheduled for ...").
    schedule_label: Mapped[str | None] = mapped_column(String(160))
    # Exact timestamps, only ever taken from a watch page.
    scheduled_start: Mapped[datetime | None] = mapped_column(DateTime)
    actual_start: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    approx_age_seconds: Mapped[int | None] = mapped_column(Integer)
    embeddable: Mapped[bool | None] = mapped_column(Boolean)
    chat_available: Mapped[bool | None] = mapped_column(Boolean)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_vertical: Mapped[bool | None] = mapped_column(Boolean)
    dvr_enabled: Mapped[bool | None] = mapped_column(Boolean)
    details_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_updated: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    channel: Mapped[Channel] = relationship(back_populates="streams")


class RefreshHistory(Base):
    __tablename__ = "refresh_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_pk: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str | None] = mapped_column(Text)
    streams_found: Mapped[int] = mapped_column(Integer, default=0)


class Client(Base):
    """An outside user of /api/v1. Only a hash of the API key is stored."""
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    max_channels: Mapped[int] = mapped_column(Integer, default=10)  # 0 means no limit
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientChannel(Base):
    """Which channels a client may see. A channel followed by several is stored once."""
    __tablename__ = "client_channels"

    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True)
    channel_pk: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
