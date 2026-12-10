"""Pydantic request and response models."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.utils.timeutil import iso_z

MAX_URLS_PER_REQUEST = 10


class ChannelCreate(BaseModel):
    url: str | None = Field(default=None, max_length=500)
    urls: list[str] = Field(default_factory=list, max_length=MAX_URLS_PER_REQUEST)

    @model_validator(mode="after")
    def _require_one(self):
        merged = ([self.url] if self.url else []) + self.urls
        merged = list(dict.fromkeys(u.strip() for u in merged if u and u.strip()))
        if not merged:
            raise ValueError("Provide at least one channel URL.")
        if len(merged) > MAX_URLS_PER_REQUEST:
            raise ValueError(f"Add at most {MAX_URLS_PER_REQUEST} channels at a time.")
        if any(len(u) > 500 for u in merged):
            raise ValueError("A channel URL is too long.")
        self.urls = merged
        return self


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: str
    name: str
    url: str
    thumbnail: str | None
    date_added: datetime
    last_checked: datetime | None
    active: bool
    last_status: str | None
    last_message: str | None
    has_more: bool

    @field_serializer("date_added", "last_checked")
    def _times(self, value: datetime | None):
        return iso_z(value)


class StreamOut(BaseModel):
    video_id: str
    video_url: str
    title: str
    thumbnail: str | None
    channel_pk: int
    channel_name: str
    status: str
    viewer_count: int | None
    viewer_text: str | None
    view_count: int | None
    like_count: int | None
    subscriber_text: str | None
    schedule_label: str | None
    scheduled_start: datetime | None
    actual_start: datetime | None
    ended_at: datetime | None
    embeddable: bool | None
    chat_available: bool | None
    last_updated: datetime

    @field_serializer("scheduled_start", "actual_start", "ended_at", "last_updated")
    def _times(self, value: datetime | None):
        return iso_z(value)

    @classmethod
    def from_model(cls, stream) -> "StreamOut":
        values = {name: getattr(stream, name) for name in cls.model_fields
                  if name not in {"video_url", "channel_name"}}
        return cls(
            **values,
            video_url=f"https://www.youtube.com/watch?v={stream.video_id}",
            channel_name=stream.channel.name,
        )


class AddResult(BaseModel):
    input: str
    ok: bool
    channel: ChannelOut | None = None
    error: str | None = None
    warning: str | None = None


class AddResponse(BaseModel):
    results: list[AddResult]


class RefreshOut(BaseModel):
    status: str
    message: str | None
    streams_found: int


class StreamLive(StreamOut):
    """What an open stream page polls."""
    warning: str | None = None


# ---- public API v1: a stable contract, kept separate from the internal shapes ----

class ApiChannel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    channel_id: str
    name: str
    url: str
    thumbnail: str | None
    last_checked: datetime | None

    @field_serializer("last_checked")
    def _times(self, value: datetime | None):
        return iso_z(value)


class ApiChannelInfo(ApiChannel):
    """One channel with figures from the streams held for it."""
    subscriber_text: str | None
    live_count: int
    upcoming_count: int
    ended_count: int


class ApiAccount(BaseModel):
    name: str
    channels_used: int
    max_channels: int | None  # None means no limit


class ApiHealth(BaseModel):
    message: str
    client: ApiAccount | None  # only when a valid key is sent
    status: str  # ok, degraded or down
    database: str  # ok or error
    youtube: str  # ok or paused
    last_check: datetime | None
    time: datetime

    @field_serializer("last_check", "time")
    def _times(self, value: datetime | None):
        return iso_z(value)


class ApiChannelCreate(BaseModel):
    url: str = Field(min_length=1, max_length=500, description="Channel URL, @handle or UC... ID")


class ClientCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    max_channels: int = Field(default=10, ge=0, le=100, description="0 means no limit")


class ClientUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100)
    max_channels: int | None = Field(default=None, ge=0, le=100, description="0 means no limit")
    active: bool | None = None


class ClientKey(BaseModel):
    id: int
    name: str
    api_key: str


class ApiStream(BaseModel):
    video_id: str
    url: str
    title: str
    thumbnail: str | None
    channel_id: str
    channel_name: str
    status: str
    concurrent_viewers: int | None
    view_count: int | None
    like_count: int | None
    scheduled_start: datetime | None
    actual_start: datetime | None
    ended_at: datetime | None
    updated_at: datetime

    @field_serializer("scheduled_start", "actual_start", "ended_at", "updated_at")
    def _times(self, value: datetime | None):
        return iso_z(value)

    @classmethod
    def from_model(cls, s) -> "ApiStream":
        return cls(
            video_id=s.video_id, url=f"https://www.youtube.com/watch?v={s.video_id}",
            title=s.title, thumbnail=s.thumbnail, channel_id=s.channel.channel_id,
            channel_name=s.channel.name, status=s.status, concurrent_viewers=s.viewer_count,
            view_count=s.view_count, like_count=s.like_count,
            scheduled_start=s.scheduled_start, actual_start=s.actual_start,
            ended_at=s.ended_at, updated_at=s.last_updated)


class ApiPage(BaseModel):
    data: list[ApiStream]
    total: int
    limit: int
    offset: int
