"""The owner's client management. Protected by the admin guard, like all owner routes."""
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app import schemas
from app.models import Client
from app.services import queries
from app.services.channel_resolver import InvalidChannelURL
from app.services.client_keys import issue_key
from app.services.refresh_service import DuplicateChannel, LimitReached
from app.services.youtube_page import YouTubeError

router = APIRouter(prefix="/api/clients", tags=["clients"])


def _client(session, client_id: int) -> Client:
    client = session.get(Client, client_id)
    if not client:
        raise HTTPException(404, "Client not found.")
    return client


def _name_free(session, name: str, keep: int | None = None) -> None:
    other = session.scalar(select(Client).where(Client.name == name))
    if other and other.id != keep:
        raise HTTPException(409, f"A client called {name} already exists.")


@router.post("", response_model=schemas.ClientKey, status_code=201)
def create_client(body: schemas.ClientCreate, request: Request):
    with request.app.state.db.session() as session:
        _name_free(session, body.name)
        client = Client(name=body.name, max_channels=body.max_channels)
        key = issue_key(client)
        session.add(client)
        session.commit()
        return schemas.ClientKey(id=client.id, name=client.name, api_key=key)


@router.patch("/{client_id}", status_code=204)
def update_client(client_id: int, body: schemas.ClientUpdate, request: Request):
    with request.app.state.db.session() as session:
        client = _client(session, client_id)
        if body.name is not None:
            _name_free(session, body.name, keep=client_id)
            client.name = body.name
        if body.max_channels is not None:
            client.max_channels = body.max_channels
        if body.active is not None:
            client.active = body.active
        session.commit()


@router.post("/{client_id}/key", response_model=schemas.ClientKey)
def replace_key(client_id: int, request: Request):
    with request.app.state.db.session() as session:
        client = _client(session, client_id)
        key = issue_key(client)
        session.commit()
        return schemas.ClientKey(id=client.id, name=client.name, api_key=key)


@router.delete("/{client_id}", status_code=204)
def delete_client(client_id: int, request: Request):
    if not request.app.state.refresh_service.delete_client(client_id):
        raise HTTPException(404, "Client not found.")


@router.post("/{client_id}/channels", status_code=201)
def assign_channel(client_id: int, body: schemas.ApiChannelCreate, request: Request):
    with request.app.state.db.session() as session:
        _client(session, client_id)
    try:
        channel = request.app.state.refresh_service.add_channel(body.url, client_id)
    except (InvalidChannelURL, DuplicateChannel, LimitReached, YouTubeError) as error:
        codes = {InvalidChannelURL: 422, DuplicateChannel: 409, LimitReached: 403}
        raise HTTPException(codes.get(type(error), 502), str(error))
    return {"name": channel.name}


@router.delete("/{client_id}/channels/{channel_id}", status_code=204)
def unassign_channel(client_id: int, channel_id: str, request: Request):
    if not request.app.state.refresh_service.remove_client_channel(client_id, channel_id):
        raise HTTPException(404, "That channel is not in their list.")


def overview(session) -> list[tuple[Client, list]]:
    """Every client with its channels, for the Clients page."""
    clients = session.scalars(select(Client).order_by(Client.created_at, Client.id))
    return [(client, queries.list_channels(session, client.id)) for client in clients]
