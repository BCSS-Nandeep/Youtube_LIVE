"""Client isolation and the owner password."""
from dataclasses import replace

import pytest

from app import clients
from app.main import create_app
from tests.conftest import browser, channel_html, ended, live

FIRST, SECOND = "UC" + "1" * 22, "UC" + "2" * 22


@pytest.fixture
def app(settings, fetcher):
    # The fake fetcher picks pages by key, so each test sets the next channel before adding it.
    return create_app(settings, fetcher)


def show(fetcher, channel_id, video):
    fetcher.pages["streams"] = channel_html([live(video * 11), ended(video.upper() * 11)],
                                            channel_id=channel_id)


def make_client(app, fetcher, capsys, name, *extra):
    clients.main(["add", name, *extra], app.state.db, fetcher)
    return {"X-API-Key": capsys.readouterr().out.strip().splitlines()[-1]}


def ids(response):
    return {row["channel_id"] for row in response.json()}


def videos(api, key):
    return {s["video_id"] for s in api.get("/api/v1/streams", headers=key).json()["data"]}


def test_each_client_sees_only_its_own_data(app, fetcher, capsys):
    api = browser(app, address="203.0.113.9", host="live.example")
    one = make_client(app, fetcher, capsys, "one")
    two = make_client(app, fetcher, capsys, "two")
    show(fetcher, FIRST, "a")
    assert api.post("/api/v1/channels", json={"url": "@first"}, headers=one).status_code == 201
    show(fetcher, SECOND, "b")
    assert api.post("/api/v1/channels", json={"url": "@second"}, headers=two).status_code == 201

    assert ids(api.get("/api/v1/channels", headers=one)) == {FIRST}
    assert ids(api.get("/api/v1/channels", headers=two)) == {SECOND}
    assert videos(api, one) == {"a" * 11, "A" * 11}
    assert videos(api, two) == {"b" * 11, "B" * 11}
    assert api.get(f"/api/v1/streams/{'b' * 11}", headers=one).status_code == 404
    other = api.get(f"/api/v1/streams?channel_id={SECOND}", headers=one).json()
    assert other["total"] == 0
    assert api.delete(f"/api/v1/channels/{SECOND}", headers=one).status_code == 404
    assert ids(api.get("/api/v1/channels", headers=two)) == {SECOND}
    # The owner's screens see everything; outsiders cannot reach them.
    assert ids(browser(app).get("/api/channels")) == {FIRST, SECOND}
    for path in ("/", "/api/channels", "/api/streams", "/docs", f"/live/{'a' * 11}"):
        assert api.get(path, headers=one).status_code == 403


def test_shared_channel_stays_until_the_last_client_removes_it(app, fetcher, capsys):
    api, owner = browser(app), browser(app)
    one = make_client(app, fetcher, capsys, "one")
    two = make_client(app, fetcher, capsys, "two")
    show(fetcher, FIRST, "a")
    for key in (one, two):
        assert api.post("/api/v1/channels", json={"url": "@first"}, headers=key).status_code == 201
    assert api.post("/api/v1/channels", json={"url": "@first"}, headers=one).status_code == 409
    assert len(owner.get("/api/channels").json()) == 1
    assert api.delete(f"/api/v1/channels/{FIRST}", headers=one).status_code == 204
    assert ids(api.get("/api/v1/channels", headers=two)) == {FIRST}
    assert videos(api, one) == set()
    assert api.delete(f"/api/v1/channels/{FIRST}", headers=two).status_code == 204
    assert owner.get("/api/channels").json() == []


def test_client_cannot_remove_the_owners_channel(app, fetcher, capsys):
    api = browser(app)
    one = make_client(app, fetcher, capsys, "one")
    show(fetcher, FIRST, "a")
    assert api.post("/api/channels", json={"url": "@first"}).status_code == 201
    assert api.get("/api/v1/channels", headers=one).json() == []  # not theirs until added
    assert api.post("/api/v1/channels", json={"url": "@first"}, headers=one).status_code == 201
    assert api.delete(f"/api/v1/channels/{FIRST}", headers=one).status_code == 204
    assert ids(api.get("/api/channels")) == {FIRST}


def test_keys_limits_and_disabling(app, fetcher, capsys):
    api = browser(app)
    one = make_client(app, fetcher, capsys, "one", "--limit", "1")
    assert api.get("/api/v1/streams").status_code == 401
    assert api.get("/api/v1/streams", headers={"X-API-Key": "nope"}).status_code == 401
    show(fetcher, FIRST, "a")
    clients.main(["assign", "one", "@first"], app.state.db, fetcher)
    before = len(fetcher.requested)
    assert api.post("/api/v1/channels", json={"url": "@second"}, headers=one).status_code == 403
    assert len(fetcher.requested) == before
    clients.main(["disable", "one"], app.state.db, fetcher)
    assert api.get("/api/v1/streams", headers=one).status_code == 401


def test_owner_password(settings, fetcher):
    app = create_app(replace(settings, admin_password="long secret"), fetcher)
    outside = browser(app, address="203.0.113.9", host="live.example")
    for client in (browser(app), outside):
        assert client.get("/").status_code == 401
        assert client.get("/api/channels", auth=("admin", "wrong")).status_code == 401
        assert client.get("/", auth=("admin", "long secret")).status_code == 200
    assert outside.post("/api/channels", json={"url": "@x"}, auth=("admin", "long secret"),
                        headers={"Origin": "https://evil.example"}).status_code == 403


def test_without_password_a_proxy_does_not_count_as_this_computer(app):
    assert browser(app).get("/").status_code == 200
    assert browser(app).get("/", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 403
    assert browser(app, host="live.example").get("/").status_code == 403


def test_owner_manages_clients_in_the_ui(app, fetcher):
    owner = browser(app)
    made = owner.post("/api/clients", json={"name": "  Acme ", "max_channels": 2}).json()
    key, base = {"X-API-Key": made["api_key"]}, f"/api/clients/{made['id']}"
    assert made["name"] == "Acme"
    assert owner.post("/api/clients", json={"name": "Acme"}).status_code == 409
    assert owner.post("/api/clients", json={"name": "   "}).status_code == 422

    show(fetcher, FIRST, "a")
    assert owner.post(f"{base}/channels", json={"url": "@first"}).status_code == 201
    page = owner.get("/clients").text
    assert "Acme" in page and "Test Channel" in page and "1 of 2" in page
    assert made["api_key"] not in page

    assert owner.patch(base, json={"name": "Acme Ltd", "active": False}).status_code == 204
    assert owner.get("/api/v1/channels", headers=key).status_code == 401
    assert owner.patch(base, json={"active": True}).status_code == 204
    fresh = {"X-API-Key": owner.post(f"{base}/key").json()["api_key"]}
    assert owner.get("/api/v1/channels", headers=key).status_code == 401
    assert ids(owner.get("/api/v1/channels", headers=fresh)) == {FIRST}

    assert owner.delete(base).status_code == 204
    assert owner.delete(base).status_code == 404
    assert owner.get("/api/v1/channels", headers=fresh).status_code == 401
    assert owner.get("/api/channels").json() == []  # nobody else followed it


def test_outsiders_cannot_manage_clients(app, fetcher, capsys):
    outside = browser(app, address="203.0.113.9", host="live.example")
    key = make_client(app, fetcher, capsys, "one")
    assert outside.get("/clients", headers=key).status_code == 403
    assert outside.post("/api/clients", json={"name": "x"}, headers=key).status_code == 403
    assert outside.delete("/api/clients/1", headers=key).status_code == 403


def test_empty_limit_means_unlimited(app, fetcher):
    owner = browser(app)
    made = owner.post("/api/clients", json={"name": "Big", "max_channels": 0}).json()
    for number, channel_id in enumerate((FIRST, SECOND)):
        show(fetcher, channel_id, "ab"[number])
        added = owner.post(f"/api/clients/{made['id']}/channels", json={"url": f"@c{number}x"})
        assert added.status_code == 201
    page = owner.get("/clients").text
    assert "2 · Unlimited" in page and 'data-limit=""' in page
    assert owner.patch(f"/api/clients/{made['id']}", json={"max_channels": 2}).status_code == 204
    assert owner.post(f"/api/clients/{made['id']}/channels", json={"url": "@more"}).status_code == 403


def test_api_docs_page_matches_the_real_api(app):
    from app.services.api_guide import ENDPOINTS
    real = {(path.removeprefix("/api/v1"), method.upper())
            for path, item in app.openapi()["paths"].items() if path.startswith("/api/v1/")
            for method in item}
    assert {(e["path"], e["method"]) for e in ENDPOINTS} == real
    page = browser(app).get("/developers")
    assert page.status_code == 200 and all(e["title"] in page.text for e in ENDPOINTS)
    outside = browser(app, address="203.0.113.9", host="live.example")
    assert outside.get("/developers").status_code == 403


def test_documentation_downloads(app):
    import io
    import json
    import zipfile
    owner = browser(app)
    for kind in ("docx", "markdown", "postman", "openapi", "zip"):
        response = owner.get(f"/developers/download/{kind}")
        assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
    assert owner.get("/developers/download/other").status_code == 404
    collection = owner.get("/developers/download/postman").json()
    assert len(collection["item"]) == 7 and collection["variable"][1] == {"key": "apiKey", "value": ""}
    archive = zipfile.ZipFile(io.BytesIO(owner.get("/developers/download/zip").content))
    assert len(archive.namelist()) == 4
    # A real address replaces the placeholder; a local one would be useless to clients.
    assert "YOUR-LIVE-SERVER" in owner.get("/developers/download/markdown").text
    outside = browser(app, address="203.0.113.9", host="live.example")
    assert outside.get("/developers/download/zip").status_code == 403
    proxied = browser(app, host="live.example")
    app.state.settings = replace(app.state.settings, admin_password="pw")
    text = proxied.get("/developers/download/openapi", auth=("a", "pw")).text
    assert json.loads(text)["servers"][0]["url"] == "http://live.example"
    word = zipfile.ZipFile(io.BytesIO(proxied.get("/developers/download/docx", auth=("a", "pw")).content))
    body = word.read("word/document.xml").decode()
    assert "http://live.example/api/v1" in body and "YOUR-LIVE-SERVER" not in body


def test_owner_tries_the_api_without_a_key(app, fetcher, capsys):
    owner = browser(app)
    one = make_client(app, fetcher, capsys, "one")
    show(fetcher, FIRST, "a")
    assert owner.post("/api/try/channels", json={"url": "@first"}).status_code == 201
    assert ids(owner.get("/api/try/channels")) == {FIRST}
    client_id = owner.get("/developers").text.split('<option value="')[2].split('"')[0]
    as_client = {"X-Test-Client": client_id}
    assert owner.get("/api/try/channels", headers=as_client).json() == []
    assert owner.get(f"/api/try/streams/{'a' * 11}", headers=as_client).status_code == 404
    assert owner.get(f"/api/try/streams/{'a' * 11}").status_code == 200
    assert owner.get("/api/try/channels", headers={"X-Test-Client": "999"}).status_code == 404
    assert owner.delete(f"/api/try/channels/{FIRST}").status_code == 204
    assert owner.get("/api/channels").json() == []
    # The key-free copy is the owner's only, and /api/v1 still insists on a key.
    outside = browser(app, address="203.0.113.9", host="live.example")
    for headers in ({}, one, as_client):
        assert outside.get("/api/try/channels", headers=headers).status_code == 403
        assert outside.post("/api/try/channels", json={"url": "@x"}, headers=headers).status_code == 403
    assert outside.get("/api/v1/channels", headers=as_client).status_code == 401


def test_channel_info_by_link_handle_name_or_id(app, fetcher, capsys):
    api = browser(app)
    one = make_client(app, fetcher, capsys, "one")
    two = make_client(app, fetcher, capsys, "two")
    show(fetcher, FIRST, "a")
    link = "https://www.youtube.com/@FirstHandle"
    assert api.post("/api/v1/channels", json={"url": link}, headers=one).status_code == 201
    before = len(fetcher.requested)

    def info(value, key=one):
        return api.get("/api/v1/channels/info", params={"channel": value}, headers=key)

    for value in (link, "youtube.com/@firsthandle/streams", "@FirstHandle", FIRST,
                  f"https://www.youtube.com/channel/{FIRST}", "Test Channel", "testchannel"):
        assert info(value).json()["channel_id"] == FIRST, value
        assert info(value, two).status_code == 404, value
        total = api.get("/api/v1/streams", params={"channel": value}, headers=one).json()["total"]
        assert total == 2, value
    body = info(link).json()
    assert (body["live_count"], body["upcoming_count"], body["ended_count"]) == (1, 0, 1)
    assert body["subscriber_text"] is None
    for value in ("@someoneelse", "https://example.com/Test Channel", "Other Name"):
        assert info(value).status_code == 404, value
    assert api.get("/api/v1/streams?channel=@someoneelse", headers=one).json()["total"] == 0
    assert len(fetcher.requested) == before  # looking up never calls YouTube
    assert api.delete("/api/v1/channels/@FirstHandle", headers=two).status_code == 404
    assert api.delete("/api/v1/channels/@FirstHandle", headers=one).status_code == 204


def test_health_greets_and_reveals_only_your_own_account(app, fetcher, capsys):
    one = make_client(app, fetcher, capsys, "Acme Media")
    make_client(app, fetcher, capsys, "Secret Client", "--limit", "0")
    outside = browser(app, address="203.0.113.9", host="live.example")
    body = outside.get("/api/v1/health").json()
    assert set(body) == {"message", "client", "status", "database", "youtube", "last_check", "time"}
    assert (body["status"], body["database"], body["client"]) == ("ok", "ok", None)
    assert body["message"] == "Hello! The LIVE API is working. Send your API key to see your account."
    mine = outside.get("/api/v1/health", headers=one)
    assert mine.json()["message"] == "Hello Acme Media! The LIVE API is working."
    assert mine.json()["client"] == {"name": "Acme Media", "channels_used": 0, "max_channels": 10}
    assert "Secret Client" not in mine.text
    wrong = outside.get("/api/v1/health", headers={"X-API-Key": "nope"})
    assert wrong.status_code == 200 and wrong.json()["client"] is None
    assert "not valid" in wrong.json()["message"]
    owner = browser(app)
    admin = owner.get("/api/try/health").json()
    assert admin["client"] is None and admin["message"] == "Hello Admin! The LIVE API is working."
    as_second = owner.get("/api/try/health", headers={"X-Test-Client": "2"}).json()["client"]
    assert as_second["name"] == "Secret Client" and as_second["max_channels"] is None
    app.state.refresh_service.watch_blocked_seconds = lambda: 60
    paused = outside.get("/api/v1/health")
    assert paused.status_code == 200 and paused.json()["status"] == "degraded"
    app.state.db.engine.dispose()
    with app.state.db.engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE refresh_history")
        connection.exec_driver_sql("DROP TABLE client_channels")
        connection.exec_driver_sql("DROP TABLE streams")
        connection.exec_driver_sql("DROP TABLE channels")
    down = outside.get("/api/v1/health")
    assert down.status_code == 503 and down.json()["status"] == "down"


def test_key_may_be_sent_as_a_bearer_token(app, fetcher, capsys):
    key = make_client(app, fetcher, capsys, "gateway")["X-API-Key"]
    api, bearer = browser(app, "203.0.113.5", "live.example.com"), {"Authorization": f"Bearer {key}"}
    assert api.get("/api/v1/channels", headers=bearer).status_code == 200
    assert api.get("/api/v1/health", headers=bearer).json()["client"]["name"] == "gateway"
    assert api.get("/api/v1/channels", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert api.get("/api/clients", headers=bearer).status_code != 200  # not an owner login


def test_hourly_add_limit_skips_unlimited_clients(app, fetcher, capsys, monkeypatch):
    monkeypatch.setattr("app.routes.api_v1.ADDS_PER_HOUR", 1)
    monkeypatch.setattr("app.routes.api_v1._adds", {})  # counts outlive each test
    api = browser(app, address="203.0.113.9", host="live.example")
    for name, limit, channels, second in (("capped", "5", (FIRST, SECOND), 429),
                                          ("open", "0", ("UC" + "3" * 22, "UC" + "4" * 22), 201)):
        key = make_client(app, fetcher, capsys, name, "--limit", limit)
        for channel, video, status in zip(channels, "ab", (201, second)):
            show(fetcher, channel, video)
            url = f"{name}-{video}"
            assert api.post("/api/v1/channels", json={"url": "@" + url}, headers=key).status_code == status
