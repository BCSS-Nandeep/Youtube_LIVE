from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app import schemas
from app.models import Stream
from app.services import chat_service, queries
from app.services.stream_classifier import ENDED, LIVE, UPCOMING
from app.services.stream_extractor import VIDEO_ID
from app.templating import templates
from app.utils.timeutil import utcnow

router = APIRouter()


@router.get("/api/streams", response_model=list[schemas.StreamOut])
def get_streams(request: Request,
                status: Literal["LIVE", "UPCOMING", "ENDED", "UNKNOWN"] | None = None,
                channel_id: int | None = None,
                q: str | None = Query(None, max_length=100)):
    with request.app.state.db.session() as session:
        streams = queries.list_streams(session, utcnow(), status, channel_id, q)
        return [schemas.StreamOut.from_model(s) for s in streams]


@router.get("/api/streams/{video_id}", response_model=schemas.StreamLive)
def get_stream(video_id: str, request: Request):
    """One stream, re-checked on YouTube when the cached copy is old."""
    if not VIDEO_ID.fullmatch(video_id):
        raise HTTPException(404, "Stream not found.")
    warning = request.app.state.refresh_service.update_stream(video_id)
    with request.app.state.db.session() as session:
        stream = session.get(Stream, video_id)
        if not stream:
            raise HTTPException(404, "Stream not found.")
        return schemas.StreamLive(**schemas.StreamOut.from_model(stream).__dict__, warning=warning)


@router.get("/live/{video_id}", include_in_schema=False)
def monitor(video_id: str, request: Request):
    stream, warning = None, None
    if VIDEO_ID.fullmatch(video_id):
        warning = request.app.state.refresh_service.update_stream(video_id)
        with request.app.state.db.session() as session:
            stream = session.get(Stream, video_id)
            if stream:
                _ = stream.channel  # load before the session closes
    if not stream:
        return templates.TemplateResponse(request, "error.html", {
            "page": "", "heading": "Stream not found",
            "message": "This video is not among the streams discovered for your channels.",
        }, status_code=404)

    chat_url = None
    if stream.status in (LIVE, UPCOMING) and stream.chat_available is not False:
        chat_url = chat_service.embed_url(video_id, request.url.hostname or "localhost")
    chat_reason = ("YouTube does not offer an embeddable chat replay for ended streams."
                   if stream.status == ENDED else "Live chat is not available for this video.")
    return templates.TemplateResponse(request, "live_monitoring.html", {
        "page": "", "stream": stream, "warning": warning,
        "chat_url": chat_url, "chat_reason": chat_reason,
    })
