"""The client API, and the owner's key-free copy of it for testing on the API Docs page.

/api/v1 needs a key, and each key sees and changes only that client's own channels.
/api/try is behind the admin guard: the owner picks a client to act as, or none for all data.
"""
import threading
import time
from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app import schemas
from app.models import Channel, Client, ClientChannel, Stream
from app.services import queries
from app.services.channel_resolver import InvalidChannelURL
from app.services.client_keys import hash_key
from app.services.refresh_service import DuplicateChannel, LimitReached
from app.services.stream_classifier import ENDED, LIVE, UPCOMING
from app.services.youtube_page import AccessBlocked, PageNotFound, YouTubeError
from app.utils.timeutil import utcnow

ADDS_PER_HOUR = 20  # each addition costs a YouTube request
ANY_FORM = "Channel link, @handle, name or UC... ID"

_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_bearer = HTTPBearer(auto_error=False)  # how API gateways usually pass a key on
_adds: dict[int, list[float]] = {}
_adds_lock = threading.Lock()


def _client_for(request: Request, key: str | None) -> int | None:
    if not key:
        return None
    with request.app.state.db.session() as session:
        return session.scalar(select(Client.id).where(
            Client.key_hash == hash_key(key), Client.active.is_(True)))


def _sent_key(header: str | None = Security(_header),
              bearer: HTTPAuthorizationCredentials | None = Security(_bearer)) -> str | None:
    return header or (bearer.credentials if bearer else None)


def require_client(request: Request, key: str | None = Depends(_sent_key)) -> int:
    """The client's database ID. Everything below is filtered by it."""
    client_id = _client_for(request, key)
    if client_id is None:
        raise HTTPException(401, "Missing or invalid API key.")
    return client_id


def key_visitor(request: Request, key: str | None = Depends(_sent_key)) -> tuple[int | None, bool]:
    """For the health check: (client if the key is good, whether a key was sent). Never refuses."""
    try:
        return _client_for(request, key), bool(key)
    except SQLAlchemyError:
        return None, False


def test_visitor(x_test_client: int | None = Header(None)) -> tuple[int | None, bool | None]:
    return x_test_client, None  # None: the owner, who has no key to send


def _account(session, client_id: int) -> schemas.ApiAccount | None:
    client = session.get(Client, client_id)
    return client and schemas.ApiAccount(
        name=client.name, max_channels=client.max_channels or None,
        channels_used=len(queries.list_channels(session, client_id)))


def _greeting(status: str, account, key_sent: bool | None) -> str:
    state = {"ok": "The LIVE API is working.",
             "degraded": "The LIVE API is working, but data may be delayed.",
             "down": "The LIVE API is not available right now."}[status]
    if account:
        return f"Hello {account.name}! {state}"
    if key_sent is None:
        return f"Hello Admin! {state}"
    if status == "down":
        return f"Hello! {state}"
    hint = ("Your API key is not valid or has been switched off." if key_sent
            else "Send your API key to see your account.")
    return f"Hello! {state} {hint}"


def test_client(request: Request, x_test_client: int | None = Header(None)) -> int | None:
    """Which client the owner is testing as. None means the owner, who sees everything."""
    if x_test_client is not None:
        with request.app.state.db.session() as session:
            if not session.get(Client, x_test_client):
                raise HTTPException(404, "Client not found.")
    return x_test_client


def _count_addition(request: Request, client_id: int) -> None:
    with request.app.state.db.session() as session:
        # A client with no channel limit has no hourly limit either.
        if session.scalar(select(Client.max_channels).where(Client.id == client_id)) == 0:
            return
    now = time.monotonic()
    with _adds_lock:
        recent = [t for t in _adds.get(client_id, []) if now - t < 3600]
        if len(recent) >= ADDS_PER_HOUR:
            raise HTTPException(429, "Too many channel additions. Try again later.")
        _adds[client_id] = [*recent, now]


def _build(router: APIRouter, who, visitor) -> APIRouter:
    """Add the endpoints to a router. ``who`` says whose data a request may touch."""
    @router.get("/health", response_model=schemas.ApiHealth)
    def health(request: Request, response: Response,
               sender: tuple[int | None, bool | None] = Depends(visitor)):
        """No key needed, for uptime monitors. A key adds that client's own account only."""
        service = request.app.state.refresh_service
        database, last_check, account = "ok", None, None
        client_id, key_sent = sender
        try:
            with request.app.state.db.session() as session:
                last_check = session.scalar(select(func.max(Channel.last_checked)))
                if client_id is not None:
                    account = _account(session, client_id)
        except SQLAlchemyError:
            database = "error"
            response.status_code = 503
        paused = service.fetcher.blocked_seconds() or service.watch_blocked_seconds()
        status = "down" if database == "error" else "degraded" if paused else "ok"
        return schemas.ApiHealth(message=_greeting(status, account, key_sent), client=account,
                                 status=status, database=database,
                                 youtube="paused" if paused else "ok",
                                 last_check=last_check, time=utcnow())

    @router.get("/channels", response_model=list[schemas.ApiChannel])
    def channels(request: Request, client_id: int | None = Depends(who)):
        with request.app.state.db.session() as session:
            return [schemas.ApiChannel.model_validate(c)
                    for c in queries.list_channels(session, client_id)]

    @router.get("/channels/info", response_model=schemas.ApiChannelInfo)
    def channel_info(request: Request,
                     channel: str = Query(min_length=1, max_length=500, description=ANY_FORM),
                     client_id: int | None = Depends(who)):
        with request.app.state.db.session() as session:
            found = queries.find_channel(session, channel, client_id)
            if not found:
                raise HTTPException(404, "That channel is not in your list. Add it first.")
            streams = queries.list_streams(session, utcnow(), channel_pk=found.id)
            counts = Counter(s.status for s in streams)
            checked = sorted((s for s in streams if s.subscriber_text and s.details_checked_at),
                             key=lambda s: s.details_checked_at)
            return schemas.ApiChannelInfo(
                **schemas.ApiChannel.model_validate(found).__dict__,
                subscriber_text=checked[-1].subscriber_text if checked else None,
                live_count=counts[LIVE], upcoming_count=counts[UPCOMING], ended_count=counts[ENDED])

    @router.post("/channels", response_model=schemas.ApiChannel, status_code=201)
    def add_channel(body: schemas.ApiChannelCreate, request: Request,
                    client_id: int | None = Depends(who)):
        if client_id is not None:
            _count_addition(request, client_id)
        try:
            channel = request.app.state.refresh_service.add_channel(body.url, client_id)
        except InvalidChannelURL as error:
            raise HTTPException(422, str(error))
        except DuplicateChannel as error:
            raise HTTPException(409, str(error))
        except LimitReached as error:
            raise HTTPException(403, str(error))
        except PageNotFound:
            raise HTTPException(404, "No YouTube channel exists at that address.")
        except AccessBlocked:
            raise HTTPException(503, "Channels cannot be added right now. Try again later.")
        except YouTubeError:
            raise HTTPException(502, "Could not read that channel from YouTube. Try again later.")
        return schemas.ApiChannel.model_validate(channel)

    @router.delete("/channels/{channel_id}", status_code=204)
    def remove_channel(channel_id: str, request: Request, client_id: int | None = Depends(who)):
        service = request.app.state.refresh_service
        with request.app.state.db.session() as session:
            found = queries.find_channel(session, channel_id, client_id)  # also takes @handle
        removed = found and (service.delete_channel(found.channel_id) if client_id is None
                             else service.remove_client_channel(client_id, found.channel_id))
        if not removed:
            raise HTTPException(404, "Channel not found.")

    @router.get("/streams", response_model=schemas.ApiPage)
    def streams(request: Request,
                status: Literal["LIVE", "UPCOMING", "ENDED", "UNKNOWN"] | None = None,
                channel: str | None = Query(None, max_length=500, description=ANY_FORM),
                channel_id: str | None = Query(None, max_length=32, include_in_schema=False),
                limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                client_id: int | None = Depends(who)):
        with request.app.state.db.session() as session:
            found = queries.list_streams(session, utcnow(), status, client_id=client_id)
            wanted = channel or channel_id
            if wanted:
                match = queries.find_channel(session, wanted, client_id)
                found = [s for s in found if match and s.channel_pk == match.id]
            page = [schemas.ApiStream.from_model(s) for s in found[offset:offset + limit]]
        return schemas.ApiPage(data=page, total=len(found), limit=limit, offset=offset)

    @router.get("/streams/{video_id}", response_model=schemas.ApiStream)
    def stream(video_id: str, request: Request, client_id: int | None = Depends(who)):
        with request.app.state.db.session() as session:
            found = session.get(Stream, video_id)
            if not found or (client_id is not None
                             and not session.get(ClientChannel, (client_id, found.channel_pk))):
                raise HTTPException(404, "Stream not found.")
            return schemas.ApiStream.from_model(found)

    return router


router = _build(APIRouter(prefix="/api/v1", tags=["public API v1"]), require_client,
                key_visitor)
try_router = _build(APIRouter(prefix="/api/try", include_in_schema=False), test_client,
                    test_visitor)
