import logging
from datetime import date, timedelta

from app.logs import DailyFileHandler


def record(text):
    return logging.makeLogRecord({"msg": text, "levelname": "INFO", "name": "test"})


def test_only_three_days_of_log_files_are_kept(tmp_path):
    (tmp_path / "live-2026-11-01.log").write_text("old")
    (tmp_path / "notes.txt").write_text("not ours")
    day = [date(2026, 12, 1)]
    handler = DailyFileHandler(tmp_path, today=lambda: day[0])
    for number in range(5):
        day[0] = date(2026, 12, 1) + timedelta(days=number)
        handler.emit(record(f"day {number}"))
    handler.close()

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "live-2026-12-03.log", "live-2026-12-04.log", "live-2026-12-05.log", "notes.txt"]
    assert "day 4" in (tmp_path / "live-2026-12-05.log").read_text()


def test_history_older_than_three_days_is_removed(settings, fetcher):
    from app.main import create_app
    from app.models import RefreshHistory
    from app.utils.timeutil import utcnow
    from tests.conftest import browser, channel_html

    fetcher.pages["streams"] = channel_html([])
    app = create_app(settings, fetcher)
    client = browser(app)
    pk = client.post("/api/channels", json={"url": "@test"}).json()["results"][0]["channel"]["id"]
    with app.state.db.session() as session:
        for days in (10, 4, 2):
            when = utcnow() - timedelta(days=days)
            session.add(RefreshHistory(channel_pk=pk, started_at=when, finished_at=when, status="ok"))
        session.commit()
    client.post(f"/api/channels/{pk}/refresh")
    with app.state.db.session() as session:
        ages = sorted((utcnow() - row.started_at).days for row in session.query(RefreshHistory))
    assert ages == [0, 0, 2]
