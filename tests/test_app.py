from datetime import datetime
from unittest.mock import Mock

import pytest
import requests
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import RefreshHistory, Stream
from app.services.youtube_page import AccessBlocked, FetchFailed, PageFetcher
from tests.conftest import channel_html, ended, live, upcoming, watch_html

LIVE_ID, SOON_ID, OLD_ID = "a" * 11, "b" * 11, "c" * 11


@pytest.fixture
def app(settings, fetcher):
    fetcher.pages["streams"] = channel_html([live(LIVE_ID), upcoming(SOON_ID), ended(OLD_ID)])
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True, start="2026-12-10T01:00:00+00:00")
    fetcher.pages[SOON_ID] = watch_html(SOON_ID, is_upcoming=True, start="2026-12-11T09:00:00+00:00")
    return create_app(settings, fetcher)


@pytest.fixture
def client(app):
    return TestClient(app)


def add(client, url="@test"):
    return client.post("/api/channels", json={"url": url})


def statuses(client):
    return {s["video_id"]: s["status"] for s in client.get("/api/streams").json()}


def test_pages_render_empty(client):
    for path in ("/", "/channels", "/static/js/app.js", "/static/css/style.css"):
        assert client.get(path).status_code == 200
    assert "No channels yet" in client.get("/").text


def test_add_refresh_list_delete(client):
    response = add(client)
    assert response.status_code == 201 and response.json()["results"][0]["ok"]
    pk = response.json()["results"][0]["channel"]["id"]
    assert statuses(client) == {LIVE_ID: "LIVE", SOON_ID: "UPCOMING", OLD_ID: "ENDED"}

    assert client.post(f"/api/channels/{pk}/refresh").json()["status"] == "ok"
    soon = client.get("/api/streams?status=UPCOMING").json()[0]
    assert soon["scheduled_start"] == "2026-12-11T09:00:00Z"
    assert len(client.get(f"/api/channels/{pk}/streams").json()) == 3
    assert [s["video_id"] for s in client.get("/api/streams?q=old").json()] == [OLD_ID]
    assert "Test Channel" in client.get("/").text

    assert client.delete(f"/api/channels/{pk}").status_code == 204
    assert client.get("/api/channels").json() == [] and statuses(client) == {}
    assert client.delete(f"/api/channels/{pk}").status_code == 404
    assert client.post(f"/api/channels/{pk}/refresh").status_code == 404


def test_add_errors(client, fetcher):
    assert add(client, "https://example.com/x").status_code == 422
    assert client.post("/api/channels", json={}).status_code == 422
    assert add(client).status_code == 201
    assert add(client).status_code == 409
    fetcher.pages["streams"] = AccessBlocked("blocked")
    assert add(client, "@other").status_code == 503
    del fetcher.pages["streams"]
    assert add(client, "@missing").status_code == 404


def test_mixed_batch_reports_each_url(client):
    response = client.post("/api/channels", json={"urls": ["@test", "nonsense"]})
    assert response.status_code == 201
    assert [r["ok"] for r in response.json()["results"]] == [True, False]


def test_failed_refresh_keeps_cache_and_records_history(app, client, fetcher):
    pk = add(client).json()["results"][0]["channel"]["id"]
    fetcher.pages["streams"] = FetchFailed("YouTube did not respond in time.")
    assert client.post(f"/api/channels/{pk}/refresh").json()["status"] == "error"
    assert statuses(client)[LIVE_ID] == "LIVE"
    assert "did not respond" in client.get("/").text
    with app.state.db.session() as session:
        assert session.query(RefreshHistory).count() == 2


def test_stream_that_left_the_listing_is_rechecked(client, fetcher):
    pk = add(client).json()["results"][0]["channel"]["id"]
    fetcher.pages["streams"] = channel_html([ended(OLD_ID)])
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, start="2026-12-10T01:00:00+00:00",
                                        end="2026-12-10T02:00:00+00:00")
    del fetcher.pages[SOON_ID]  # cannot be verified
    assert client.post(f"/api/channels/{pk}/refresh").json()["status"] == "partial"
    assert statuses(client) == {LIVE_ID: "ENDED", SOON_ID: "UNKNOWN", OLD_ID: "ENDED"}


def test_duplicate_listing_entries_do_not_crash(client, fetcher):
    fetcher.pages["streams"] = channel_html([live(LIVE_ID), live(LIVE_ID)])
    assert add(client).status_code == 201
    assert len(statuses(client)) == 1


def test_manual_refresh_cooldown(settings, fetcher):
    from dataclasses import replace
    fetcher.pages["streams"] = channel_html([ended(OLD_ID)])
    client = TestClient(create_app(replace(settings, manual_refresh_cooldown=60), fetcher))
    pk = add(client).json()["results"][0]["channel"]["id"]
    assert client.post(f"/api/channels/{pk}/refresh").status_code == 429


def test_dashboard_does_not_scrape(client, fetcher):
    add(client)
    before = len(fetcher.requested)
    client.get("/"), client.get("/channels"), client.get("/api/streams")
    assert len(fetcher.requested) == before


def test_monitoring_page(app, client, fetcher):
    add(client)
    page = client.get(f"/live/{LIVE_ID}").text
    assert f"youtube.com/embed/{LIVE_ID}" in page
    assert "live_chat?v=" in page and "embed_domain=testserver" in page
    assert "live_chat?v=" not in client.get(f"/live/{OLD_ID}").text.split("<aside class=\"chat\">")[1]
    assert client.get("/live/zzzzzzzzzzz").status_code == 404
    assert client.get("/live/bad").status_code == 404

    make_stale(app, LIVE_ID)
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True, embeddable=False)
    assert "disabled playback" in client.get(f"/live/{LIVE_ID}").text


def response(status, url="https://www.youtube.com/@x/streams"):
    return Mock(status_code=status, url=url, text="ok")


@pytest.mark.parametrize("reply", [
    response(429), response(403), response(200, "https://consent.youtube.com/m"),
    response(200, "https://www.google.com/sorry/index"),
])
def test_blocks_pause_all_requests(reply):
    session = Mock(spec=requests.Session, cookies=Mock())
    session.get.return_value = reply
    fetcher = PageFetcher("test", 5, 0, session=session)
    with pytest.raises(AccessBlocked):
        fetcher.get("https://www.youtube.com/@x/streams")
    with pytest.raises(AccessBlocked):
        fetcher.get("https://www.youtube.com/@x/streams")
    assert session.get.call_count == 1 and fetcher.blocked_seconds() > 0


def test_timeout_is_reported():
    session = Mock(spec=requests.Session, cookies=Mock())
    session.get.side_effect = requests.Timeout()
    with pytest.raises(FetchFailed, match="in time"):
        PageFetcher("test", 5, 0, session=session).get("https://www.youtube.com/@x")


def test_bot_challenge_stops_video_page_requests(client, fetcher):
    challenge = ('<script>var ytInitialPlayerResponse = {"playabilityStatus": {"status": '
                 '"LOGIN_REQUIRED", "reason": "Sign in to confirm you’re not a bot"}};</script>')
    fetcher.pages[LIVE_ID] = fetcher.pages[SOON_ID] = challenge
    pk = add(client).json()["results"][0]["channel"]["id"]
    result = client.post(f"/api/channels/{pk}/refresh").json()
    assert result["status"] == "partial" and "not a bot" in result["message"]
    assert sum("watch?v=" in url for url in fetcher.requested) == 1
    client.get(f"/live/{SOON_ID}")
    assert sum("watch?v=" in url for url in fetcher.requested) == 1
    assert statuses(client)[LIVE_ID] == "LIVE"  # listing data is kept


def test_adding_by_name_says_what_it_matched(client, fetcher):
    result = add(client, "Test Channel").json()["results"][0]
    assert result["ok"] and "@TestChannel" in result["warning"]
    assert fetcher.requested[0].endswith("/@TestChannel/streams")
    del fetcher.pages["streams"]
    assert "Paste the channel's URL" in add(client, "No Such Name").json()["results"][0]["error"]


def test_live_hub_lists_only_running_streams(client):
    add(client)
    page = client.get("/live").text
    assert f"/live/{LIVE_ID}" in page
    assert f"/live/{SOON_ID}" not in page and f"/live/{OLD_ID}" not in page
    assert "<b>1</b>" in client.get("/channels").text  # sidebar live count
    assert "data-back" in client.get(f"/live/{LIVE_ID}").text


def make_stale(app, video_id):
    with app.state.db.session() as session:
        session.get(Stream, video_id).details_checked_at = datetime(2000, 1, 1)
        session.commit()
    app.state.refresh_service._attempts.clear()


def test_stream_polling_updates_figures_and_limits_requests(app, client, fetcher):
    add(client)
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True, likes=779771,
                                        views=1000, watching=8532)
    first = client.get(f"/api/streams/{LIVE_ID}").json()
    assert (first["like_count"], first["view_count"], first["viewer_text"]) == (
        779771, 1000, "8,532 watching")
    before = len(fetcher.requested)
    for _ in range(5):
        client.get(f"/api/streams/{LIVE_ID}")
    assert len(fetcher.requested) == before  # served from cache

    make_stale(app, LIVE_ID)
    fetcher.pages[LIVE_ID] = FetchFailed("down")
    for _ in range(3):
        assert "down" in client.get(f"/api/streams/{LIVE_ID}").json()["warning"]
    assert len(fetcher.requested) == before + 1  # failures are not retried every poll
    assert client.get("/api/streams/zzzzzzzzzzz").status_code == 404


def test_public_api_needs_a_key(client, settings, fetcher):
    assert client.get("/api/v1/streams").status_code == 503
    from dataclasses import replace
    keyed = TestClient(create_app(replace(settings, api_keys=("secret",)), fetcher))
    add(keyed)
    assert keyed.get("/api/v1/streams").status_code == 401
    assert keyed.get("/api/v1/streams", headers={"X-API-Key": "nope"}).status_code == 401
    before = len(fetcher.requested)
    good = {"X-API-Key": "secret"}
    page = keyed.get("/api/v1/streams?status=LIVE&limit=1", headers=good).json()
    assert page["total"] == 1 and page["data"][0]["video_id"] == LIVE_ID
    assert keyed.get(f"/api/v1/streams/{LIVE_ID}", headers=good).status_code == 200
    assert keyed.get("/api/v1/channels", headers=good).json()[0]["name"] == "Test Channel"
    assert len(fetcher.requested) == before


def test_old_database_gains_new_columns(tmp_path):
    import sqlite3
    from app.database import Database
    path = tmp_path / "old.db"
    Database(f"sqlite:///{path}").create_tables()
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE streams DROP COLUMN like_count")
    Database(f"sqlite:///{path}").create_tables()
    with sqlite3.connect(path) as db:
        assert "like_count" in [r[1] for r in db.execute("PRAGMA table_info(streams)")]


def test_stream_page_has_one_chat_rewind_and_autoplay(client, fetcher):
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True, dvr=True)
    add(client)
    page = client.get(f"/live/{LIVE_ID}").text
    assert page.count(f"live_chat?v={LIVE_ID}&amp;embed_domain=testserver") == 1
    assert 'data-seek="live"' in page and "autoplay=1" in page
    assert all(f'data-view="{view}"' in page for view in ("top", "live", "split"))
    assert "<dt>Posted</dt>" in page and 'datetime="2026-12-09T21:16:14Z"' in page


def test_no_rewind_buttons_when_the_channel_disables_it(client, fetcher):
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True)
    add(client)
    page = client.get(f"/live/{LIVE_ID}").text
    assert "Turned off by this channel" in page and "data-seek" not in page


@pytest.mark.parametrize("size,vertical", [((1080, 1920), True), ((1920, 1080), False)])
def test_vertical_streams_get_the_tall_layout(client, fetcher, size, vertical):
    fetcher.pages[LIVE_ID] = watch_html(LIVE_ID, live_now=True, size=size)
    add(client)
    assert ('class="monitor vertical"' in client.get(f"/live/{LIVE_ID}").text) is vertical
