import pytest

from app.services import stream_classifier as c
from app.services.channel_resolver import InvalidChannelURL, channel_path
from app.services.stream_extractor import parse_channel_page, parse_watch_page
from app.services.youtube_page import PageFormatError
from app.utils.timeutil import relative_age_seconds
from tests.conftest import channel_html, ended, live, lockup, upcoming, watch_html

UC = "UC" + "x" * 22


@pytest.mark.parametrize("value,expected", [
    ("https://www.youtube.com/@NASA", "/@NASA"),
    ("youtube.com/@NASA/streams?x=1", "/@NASA"),
    ("@LofiGirl", "/@LofiGirl"),
    ("NASA", "/@NASA"),
    ("Sky News", "/@SkyNews"),
    (f"https://m.youtube.com/channel/{UC}/videos", f"/channel/{UC}"),
    (UC, f"/channel/{UC}"),
    ("https://youtube.com/c/Name", "/c/Name"),
    ("https://youtube.com/user/Name", "/user/Name"),
])
def test_valid_channel_urls(value, expected):
    assert channel_path(value) == expected


@pytest.mark.parametrize("value", [
    "", "ab", "youtube.com", "https://example.com/@NASA", "https://youtube.com.evil.io/@NASA",
    "https://www.youtube.com/watch?v=abcdefghijk", "https://youtube.com/channel/short",
    "ftp://youtube.com/@NASA", "https://youtu.be/abcdefghijk", "http://[bad",
])
def test_invalid_channel_urls(value):
    with pytest.raises(InvalidChannelURL):
        channel_path(value)


@pytest.mark.parametrize("as_json_tag", [False, True])
def test_both_page_layouts_and_classification(as_json_tag):
    items = [live("a" * 11), upcoming("b" * 11), ended("c" * 11),
             lockup("d" * 11, metadata=["12 views"]), {"continuationItemRenderer": {}}]
    page = parse_channel_page(channel_html(items, as_json_tag=as_json_tag))
    assert page.has_streams_tab and page.has_more
    assert [c.classify_listing(s) for s in page.streams] == ["LIVE", "UPCOMING", "ENDED", "UNKNOWN"]
    assert c.viewer_count(page.streams[0]) == (5300, "5.3K watching")
    assert c.viewer_count(page.streams[2]) == (None, None)  # total views are not viewers


def test_home_tab_videos_are_not_streams():
    page = parse_channel_page(channel_html([ended("a" * 11)], selected="featured"))
    assert not page.has_streams_tab and page.streams == []


def test_unreadable_pages_raise():
    with pytest.raises(PageFormatError):
        parse_channel_page("<html>nothing here</html>")
    with pytest.raises(PageFormatError):
        parse_channel_page(channel_html([{"richItemRenderer": {"content": {"newThing": {}}}}]))


@pytest.mark.parametrize("kwargs,expected", [
    (dict(live_now=True, start="2026-12-10T01:00:00+00:00"), "LIVE"),
    (dict(is_upcoming=True, start="2026-12-11T09:00:00+00:00"), "UPCOMING"),
    (dict(start="2026-12-07T20:00:00+00:00", end="2026-12-07T21:00:00+00:00"), "ENDED"),
    (dict(), "UNKNOWN"),
])
def test_watch_page_classification(kwargs, expected):
    details = parse_watch_page(watch_html("a" * 11, **kwargs), "a" * 11)
    assert c.classify_details(details) == expected


def test_watch_page_for_another_video_is_rejected():
    with pytest.raises(PageFormatError):
        parse_watch_page(watch_html("a" * 11), "b" * 11)


def test_relative_age():
    assert relative_age_seconds("Streamed 2d ago") == 2 * 86400
    assert relative_age_seconds("Streamed 1mo ago") == 2592000
    assert relative_age_seconds("Streamed 3 weeks ago") == 3 * 604800
    assert relative_age_seconds("Scheduled for later") is None


def test_elapsed_since_start():
    from datetime import datetime, timedelta
    from app.utils.timeutil import elapsed
    now = datetime(2026, 12, 10, 12, 0)
    assert elapsed(now - timedelta(minutes=25), now) == "25 min"
    assert elapsed(now - timedelta(hours=2, minutes=15), now) == "2 h 15 min"
    assert elapsed(now - timedelta(days=1), now) == "1 day"
    assert elapsed(now - timedelta(days=1913), now) == "1,913 days"
    assert elapsed(None) == ""
