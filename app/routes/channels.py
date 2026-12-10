from fastapi import APIRouter, HTTPException, Request, Response

from app import schemas
from app.models import Channel
from app.services import queries
from app.services.channel_resolver import InvalidChannelURL, name_to_handle
from app.services.refresh_service import ChannelMissing, DuplicateChannel, TooSoon
from app.services.youtube_page import AccessBlocked, PageNotFound, YouTubeError
from app.utils.timeutil import utcnow

router = APIRouter(prefix="/api/channels", tags=["channels"])

# Handlers are plain `def` so FastAPI runs the blocking work in its thread pool.


def _status_for(error: Exception) -> int:
    for kind, code in ((InvalidChannelURL, 422), (DuplicateChannel, 409), (PageNotFound, 404),
                       (AccessBlocked, 503), (YouTubeError, 502)):
        if isinstance(error, kind):
            return code
    return 500


@router.post("", response_model=schemas.AddResponse, status_code=201)
def add_channels(body: schemas.ChannelCreate, request: Request, response: Response):
    service = request.app.state.refresh_service
    results, first_failure = [], None
    for url in body.urls:
        guess = name_to_handle(url)  # set when a plain name was typed
        try:
            channel = service.add_channel(url)
        except (InvalidChannelURL, DuplicateChannel, YouTubeError) as error:
            first_failure = first_failure or _status_for(error)
            message = str(error)
            if isinstance(error, PageNotFound):
                message = (f"No channel has the handle {guess}. Paste the channel's URL instead."
                           if guess else "No YouTube channel exists at that address.")
            results.append(schemas.AddResult(input=url, ok=False, error=message))
        else:
            matched = (f"Matched by name to {guess}. Check it is the channel you meant."
                       if guess else None)
            results.append(schemas.AddResult(
                input=url, ok=True, channel=schemas.ChannelOut.model_validate(channel),
                warning=" ".join(filter(None, [matched, channel.last_message])) or None))
    if not any(r.ok for r in results):
        response.status_code = first_failure
    return schemas.AddResponse(results=results)


@router.get("", response_model=list[schemas.ChannelOut])
def get_channels(request: Request):
    with request.app.state.db.session() as session:
        return [schemas.ChannelOut.model_validate(c) for c in queries.list_channels(session)]


@router.delete("/{channel_pk}", status_code=204)
def delete_channel(channel_pk: int, request: Request):
    with request.app.state.db.session() as session:
        channel = session.get(Channel, channel_pk)
        if not channel:
            raise HTTPException(404, "Channel not found.")
        session.delete(channel)
        session.commit()


@router.post("/{channel_pk}/refresh", response_model=schemas.RefreshOut)
def refresh_channel(channel_pk: int, request: Request):
    try:
        result = request.app.state.refresh_service.refresh_channel(channel_pk, manual=True)
    except ChannelMissing:
        raise HTTPException(404, "Channel not found.")
    except TooSoon as error:
        raise HTTPException(429, str(error))
    return schemas.RefreshOut(status=result.status, message=result.message,
                              streams_found=result.streams_found)


@router.get("/{channel_pk}/streams", response_model=list[schemas.StreamOut])
def channel_streams(channel_pk: int, request: Request):
    with request.app.state.db.session() as session:
        if not session.get(Channel, channel_pk):
            raise HTTPException(404, "Channel not found.")
        streams = queries.list_streams(session, utcnow(), channel_pk=channel_pk)
        return [schemas.StreamOut.from_model(s) for s in streams]
