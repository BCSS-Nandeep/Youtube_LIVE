from fastapi import APIRouter, Request

from app.services import queries
from app.services.stream_classifier import STATUSES
from app.templating import templates
from app.utils.timeutil import utcnow

router = APIRouter(include_in_schema=False)


def _context(request: Request, page: str) -> dict:
    now = utcnow()
    with request.app.state.db.session() as session:
        channels = queries.list_channels(session)
        streams = queries.list_streams(session, now)
    counts = {c.id: dict.fromkeys(STATUSES, 0) for c in channels}
    for stream in streams:
        counts[stream.channel_pk][stream.status] += 1
    return {
        "page": page,
        "counts": counts,
        "channels": channels,
        "groups": {status: [s for s in streams if s.status == status] for status in STATUSES},
        "stats": queries.summary(channels, streams, now),
        "blocked_seconds": request.app.state.refresh_service.fetcher.blocked_seconds(),
        "refresh_interval": request.app.state.settings.refresh_interval,
        "background_refresh": request.app.state.settings.background_refresh,
    }


@router.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(request, "dashboard.html", _context(request, "dashboard"))


@router.get("/live")
def live_hub(request: Request):
    return templates.TemplateResponse(request, "live_now.html", _context(request, "live"))


@router.get("/channels")
def channels_page(request: Request):
    return templates.TemplateResponse(request, "channels.html", _context(request, "channels"))
