"""Read-only public API for other applications. Off until API_KEYS is set.

It only ever serves stored data, so API clients cannot cause requests to YouTube.
"""
import hmac
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Security
from fastapi.security import APIKeyHeader

from app import schemas
from app.models import Stream
from app.services import queries
from app.utils.timeutil import utcnow

_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_key(request: Request, key: str | None = Security(_header)) -> None:
    keys = request.app.state.settings.api_keys
    if not keys:
        raise HTTPException(503, "The public API is not enabled on this server.")
    if not key or not any(hmac.compare_digest(key.encode(), k.encode()) for k in keys):
        raise HTTPException(401, "Missing or invalid API key.")


router = APIRouter(prefix="/api/v1", tags=["public API v1"], dependencies=[Depends(require_key)])


@router.get("/channels", response_model=list[schemas.ApiChannel])
def channels(request: Request):
    with request.app.state.db.session() as session:
        return [schemas.ApiChannel.model_validate(c) for c in queries.list_channels(session)]


@router.get("/streams", response_model=schemas.ApiPage)
def streams(request: Request,
            status: Literal["LIVE", "UPCOMING", "ENDED", "UNKNOWN"] | None = None,
            channel_id: str | None = Query(None, max_length=32, description="UC... ID"),
            limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    with request.app.state.db.session() as session:
        found = queries.list_streams(session, utcnow(), status)
        if channel_id:
            found = [s for s in found if s.channel.channel_id == channel_id]
        page = [schemas.ApiStream.from_model(s) for s in found[offset:offset + limit]]
    return schemas.ApiPage(data=page, total=len(found), limit=limit, offset=offset)


@router.get("/streams/{video_id}", response_model=schemas.ApiStream)
def stream(video_id: str, request: Request):
    with request.app.state.db.session() as session:
        found = session.get(Stream, video_id)
        if not found:
            raise HTTPException(404, "Stream not found.")
        return schemas.ApiStream.from_model(found)
