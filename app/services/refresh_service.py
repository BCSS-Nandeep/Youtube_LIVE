"""Discover streams for channels, store them, and refresh them on a schedule."""
import asyncio
import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import func, select

from app.config import Settings
from app.database import Database
from app.logs import KEEP_DAYS
from app.models import Channel, Client, ClientChannel, RefreshHistory, Stream
from app.services import channel_resolver, stream_classifier as classifier
from app.services.stream_extractor import (ChannelPage, VideoDetails, parse_channel_page,
                                           parse_watch_page)
from app.services.youtube_page import YOUTUBE, AccessBlocked, PageFetcher, YouTubeError
from app.utils.timeutil import relative_age_seconds, utcnow

log = logging.getLogger("live.refresh")

SCHEDULER_TICK = 15
HISTORY_AGE = timedelta(days=KEEP_DAYS)
ENDED_CACHE = timedelta(minutes=10)
WATCH_COOLDOWN = 30 * 60


class DuplicateChannel(Exception):
    pass


class ChannelMissing(Exception):
    pass


class TooSoon(Exception):
    pass


class LimitReached(Exception):
    pass


class RefreshService:
    def __init__(self, database: Database, fetcher: PageFetcher, settings: Settings):
        self.db = database
        self.fetcher = fetcher
        self.settings = settings
        self._write_lock = threading.Lock()  # one add/refresh at a time
        self._watch_blocked_until = 0.0
        self._attempts: dict[str, tuple] = {}  # video_id -> (when, warning)
        self._attempts_lock = threading.Lock()

    # ---- adding ---------------------------------------------------------

    def add_channel(self, raw_url: str, client_id: int | None = None) -> Channel:
        """Monitor a channel for the owner, or add it to one API client's list."""
        path = channel_resolver.channel_path(raw_url)
        if client_id is not None:
            self._check_limit(client_id)  # before spending a YouTube request
        page = parse_channel_page(self.fetcher.get(channel_resolver.streams_url(path)))
        with self._write_lock:
            with self.db.session() as session:
                if client_id is not None:
                    self._check_limit(client_id)
                channel = session.scalar(select(Channel).where(Channel.channel_id == page.channel_id))
                created = channel is None
                if created:
                    channel = Channel(channel_id=page.channel_id, name=page.name,
                                      url=channel_resolver.channel_url(path),
                                      thumbnail=page.thumbnail, client_only=client_id is not None)
                    session.add(channel)
                    session.flush()
                elif client_id is None:
                    if not channel.client_only:
                        raise DuplicateChannel(f"{page.name} is already being monitored.")
                    channel.client_only = False
                if client_id is not None:
                    if session.get(ClientChannel, (client_id, channel.id)):
                        raise DuplicateChannel(f"{page.name} is already in your list.")
                    session.add(ClientChannel(client_id=client_id, channel_pk=channel.id))
                session.commit()
                channel_pk = channel.id
            if created:
                # Store what the listing says now; exact times follow in the background.
                self._store(channel_pk, page, detail_budget=0, started=utcnow())
        with self.db.session() as session:
            return session.get(Channel, channel_pk)

    def _check_limit(self, client_id: int) -> None:
        with self.db.session() as session:
            client = session.get(Client, client_id)
            if not client:  # deleted while the request was waiting
                raise LimitReached("This client no longer exists.")
            limit = client.max_channels
            used = session.scalar(select(func.count()).select_from(ClientChannel)
                                  .where(ClientChannel.client_id == client_id))
        if limit and used >= limit:
            raise LimitReached(f"Your limit of {limit} channels is reached.")

    def remove_client_channel(self, client_id: int, channel_id: str) -> bool:
        """Take a channel off one client's list. Other users of it are not affected."""
        with self._write_lock:
            with self.db.session() as session:
                channel = session.scalar(select(Channel).where(Channel.channel_id == channel_id))
                link = channel and session.get(ClientChannel, (client_id, channel.id))
                if not link:
                    return False
                session.delete(link)
                session.flush()
                if channel.client_only and not session.scalar(
                        select(ClientChannel).where(ClientChannel.channel_pk == channel.id).limit(1)):
                    session.delete(channel)
                session.commit()
                return True

    def delete_channel(self, channel_id: str) -> bool:
        """Stop monitoring a channel altogether, for the owner and every client."""
        with self._write_lock:
            with self.db.session() as session:
                channel = session.scalar(select(Channel).where(Channel.channel_id == channel_id))
                if not channel:
                    return False
                session.delete(channel)
                session.commit()
                return True

    def delete_client(self, client_id: int) -> bool:
        """Delete a client, and the channels that nobody else follows."""
        with self._write_lock:
            with self.db.session() as session:
                client = session.get(Client, client_id)
                if not client:
                    return False
                followed = list(session.scalars(select(ClientChannel.channel_pk)
                                                .where(ClientChannel.client_id == client_id)))
                session.delete(client)
                session.flush()  # the database removes the client's links
                for channel_pk in followed:
                    channel = session.get(Channel, channel_pk)
                    if channel.client_only and not session.scalar(select(ClientChannel).where(
                            ClientChannel.channel_pk == channel_pk).limit(1)):
                        session.delete(channel)
                session.commit()
                return True

    # ---- refreshing -----------------------------------------------------

    def refresh_channel(self, channel_pk: int, manual: bool = False) -> RefreshHistory:
        with self._write_lock:
            started = utcnow()
            with self.db.session() as session:
                channel = session.get(Channel, channel_pk)
                if not channel:
                    raise ChannelMissing()
                cooldown = timedelta(seconds=self.settings.manual_refresh_cooldown)
                if (manual and not channel.needs_refresh and channel.last_checked
                        and started - channel.last_checked < cooldown):
                    raise TooSoon("This channel was checked moments ago. Try again shortly.")
                url = f"{YOUTUBE}/channel/{channel.channel_id}/streams"
            try:
                page = parse_channel_page(self.fetcher.get(url))
            except YouTubeError as error:
                return self._record_failure(channel_pk, started, str(error))
            return self._store(channel_pk, page, self.settings.max_detail_requests, started)

    def _record_failure(self, channel_pk, started, message) -> RefreshHistory:
        """Keep cached streams untouched; just report that they may be stale."""
        with self.db.session() as session:
            channel = self._channel(session, channel_pk)
            channel.last_checked = utcnow()
            channel.needs_refresh = False
            channel.last_status = "error"
            channel.last_message = message
            history = self._history(session, channel_pk, started, "error", message, 0)
            session.commit()
            return history

    def _channel(self, session, channel_pk: int) -> Channel:
        channel = session.get(Channel, channel_pk)
        if not channel:  # removed while we were fetching
            raise ChannelMissing()
        return channel

    def _store(self, channel_pk: int, page: ChannelPage, detail_budget: int,
               started) -> RefreshHistory:
        wanted = self._save_listing(channel_pk, page)
        # Network calls happen outside any database transaction.
        detail_errors = []
        for video_id in wanted[:detail_budget]:
            try:
                details = self._fetch_details(video_id)
            except AccessBlocked as error:
                detail_errors.append(str(error))
                break
            except YouTubeError as error:
                detail_errors.append(f"{video_id}: {error}")
                continue
            self._save_details(details)

        notes, status = [], "ok"
        if not page.has_streams_tab:
            notes.append("This channel has no public Live tab right now.")
        if page.unreadable_items:
            status = "partial"
            notes.append(f"{page.unreadable_items} entries could not be read.")
        if detail_errors:
            status = "partial"
            notes.append(f"Some video details are missing. {detail_errors[0]}")

        with self.db.session() as session:
            channel = self._channel(session, channel_pk)
            channel.has_more = page.has_more
            channel.last_checked = utcnow()
            channel.needs_refresh = bool(wanted) and detail_budget == 0
            channel.last_status = status
            channel.last_message = " ".join(notes) or None
            history = self._history(session, channel_pk, started, status,
                                    channel.last_message, len(page.streams))
            session.commit()
            return history

    def _save_listing(self, channel_pk: int, page: ChannelPage) -> list[str]:
        """Upsert the listed streams. Returns video IDs that need a watch page check."""
        with self.db.session() as session:
            channel = self._channel(session, channel_pk)
            channel.name = page.name
            channel.thumbnail = page.thumbnail or channel.thumbnail
            known = {s.video_id: s for s in session.scalars(
                select(Stream).where(Stream.channel_pk == channel_pk))}
            now = utcnow()
            seen: set[str] = set()
            wanted: list[str] = []

            for listed in page.streams:
                if listed.video_id in seen:
                    continue
                seen.add(listed.video_id)
                stream = known.get(listed.video_id)
                if stream is None:
                    if session.get(Stream, listed.video_id):  # listed by another channel too
                        continue
                    stream = Stream(video_id=listed.video_id, channel_pk=channel_pk,
                                    status=classifier.UNKNOWN)
                    session.add(stream)
                status = classifier.classify_listing(listed)
                label = classifier.schedule_label(listed)
                changed = status != stream.status or (
                    status == classifier.UPCOMING and label != stream.schedule_label)
                if status == classifier.UNKNOWN and stream.status == classifier.ENDED:
                    status, changed = classifier.ENDED, False  # already confirmed
                stream.title = listed.title
                stream.thumbnail = listed.thumbnail or stream.thumbnail
                stream.status = status
                stream.schedule_label = label or stream.schedule_label
                if status == classifier.LIVE:
                    stream.viewer_count, stream.viewer_text = classifier.viewer_count(listed)
                elif status != classifier.UPCOMING or changed:
                    stream.viewer_count, stream.viewer_text = None, None
                if status == classifier.ENDED:
                    stream.approx_age_seconds = relative_age_seconds(label)
                if changed:
                    stream.details_checked_at = None
                    if status == classifier.UPCOMING:
                        stream.scheduled_start = None
                stream.last_updated = now
                if status in (classifier.LIVE, classifier.UPCOMING) and not stream.details_checked_at:
                    wanted.append(stream.video_id)

            # Streams we thought were live/upcoming but which left the first page.
            for video_id, stream in known.items():
                if video_id not in seen and stream.status in (classifier.LIVE, classifier.UPCOMING):
                    stream.status = classifier.UNKNOWN
                    stream.viewer_count, stream.viewer_text = None, None
                    stream.last_updated = now
                    wanted.insert(0, video_id)
            session.commit()
            return wanted

    def _save_details(self, details: VideoDetails) -> None:
        with self.db.session() as session:
            stream = session.get(Stream, details.video_id)
            if stream:
                self._apply_details(stream, details)
                session.commit()

    def _history(self, session, channel_pk, started, status, message, found) -> RefreshHistory:
        history = RefreshHistory(channel_pk=channel_pk, started_at=started, finished_at=utcnow(),
                                 status=status, message=message, streams_found=found)
        session.add(history)
        old = session.scalars(
            select(RefreshHistory).where(RefreshHistory.channel_pk == channel_pk,
                                         RefreshHistory.started_at < utcnow() - HISTORY_AGE))
        for row in old:
            session.delete(row)
        return history

    # ---- single video ---------------------------------------------------

    def watch_blocked_seconds(self) -> int:
        return max(0, int(self._watch_blocked_until - time.monotonic()))

    def _fetch_details(self, video_id: str) -> VideoDetails:
        """Fetch a watch page. A bot challenge stops all watch page requests for a while."""
        remaining = self.watch_blocked_seconds()
        if remaining:
            raise AccessBlocked(
                f"YouTube challenged video page requests, so they are paused for about "
                f"{remaining // 60 + 1} min. Stream lists still update.")
        try:
            return parse_watch_page(self.fetcher.get(f"{YOUTUBE}/watch?v={video_id}"), video_id)
        except AccessBlocked as error:
            self._watch_blocked_until = time.monotonic() + WATCH_COOLDOWN
            raise AccessBlocked(f"{error} Video page requests are paused for "
                                f"{WATCH_COOLDOWN // 60} min; stream lists still update.") from error

    def _apply_details(self, stream: Stream, details: VideoDetails) -> None:
        status = classifier.classify_details(details)
        stream.status = status
        stream.title = details.title or stream.title
        stream.embeddable = details.embeddable
        stream.chat_available = details.chat_available
        stream.dvr_enabled = details.dvr_enabled
        if details.is_vertical is not None:
            stream.is_vertical = details.is_vertical
        stream.published_at = details.published_at or stream.published_at
        stream.scheduled_start = details.start if status == classifier.UPCOMING else stream.scheduled_start
        if status in (classifier.LIVE, classifier.ENDED):
            stream.actual_start = details.start
        stream.ended_at = details.end if status == classifier.ENDED else None
        if status == classifier.LIVE:
            if details.watching is not None:
                stream.viewer_count = details.watching
                stream.viewer_text = f"{details.watching:,} watching"
        elif status == classifier.UPCOMING and details.waiting is not None:
            stream.viewer_count, stream.viewer_text = None, f"{details.waiting:,} waiting"
        else:
            stream.viewer_count, stream.viewer_text = None, None
        stream.view_count = details.view_count
        stream.like_count = details.like_count
        stream.subscriber_text = details.subscriber_text or stream.subscriber_text
        stream.details_checked_at = stream.last_updated = utcnow()

    def update_stream(self, video_id: str) -> str | None:
        """Keep a watched video current. Returns a warning, or None.

        YouTube is asked at most once per interval for each video, however many pages are
        open, and failures are cached too so they are not retried on every poll.
        """
        with self.db.session() as session:
            stream = session.get(Stream, video_id)
            if not stream:
                return None
            ttl = (ENDED_CACHE if stream.status == classifier.ENDED
                   else timedelta(seconds=self.settings.live_update_interval))
            checked = stream.details_checked_at
        now = utcnow()
        with self._attempts_lock:
            when, warning = self._attempts.get(video_id, (None, None))
            if when and now - when < ttl:
                return warning
            if checked and now - checked < ttl:
                return None
            self._attempts[video_id] = (now, None)
        try:
            self._save_details(self._fetch_details(video_id))
        except YouTubeError as error:
            warning = f"Showing cached information. {error}"
            with self._attempts_lock:
                self._attempts[video_id] = (now, warning)
            return warning
        return None

    # ---- scheduler ------------------------------------------------------

    def due_channel(self) -> int | None:
        cutoff = utcnow() - timedelta(seconds=self.settings.refresh_interval)
        with self.db.session() as session:
            return session.scalar(
                select(Channel.id)
                .where(Channel.active.is_(True),
                       Channel.needs_refresh.is_(True) | Channel.last_checked.is_(None)
                       | (Channel.last_checked < cutoff))
                .order_by(Channel.needs_refresh.desc(), Channel.last_checked.asc())
                .limit(1))

    async def run_forever(self) -> None:
        while True:
            try:
                channel_pk = None if self.fetcher.blocked_seconds() else self.due_channel()
                if channel_pk is not None:
                    await asyncio.to_thread(self.refresh_channel, channel_pk)
                    continue
            except ChannelMissing:
                continue
            except Exception:  # the scheduler must survive anything
                log.exception("Background refresh failed")
            await asyncio.sleep(SCHEDULER_TICK)
