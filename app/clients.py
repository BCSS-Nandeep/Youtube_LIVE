"""Manage API clients: python -m app.clients --help"""
import argparse
import sys

from sqlalchemy import func, select

from app.config import settings
from app.database import Database
from app.models import Channel, Client, ClientChannel
from app.services.channel_resolver import InvalidChannelURL
from app.services.client_keys import issue_key
from app.services.refresh_service import DuplicateChannel, LimitReached, RefreshService
from app.services.youtube_page import PageFetcher, YouTubeError


def _find(session, name: str) -> Client:
    client = session.scalar(select(Client).where(Client.name == name))
    if not client:
        sys.exit(f"No client called {name!r}.")
    return client


def _show_key(name: str, key: str) -> None:
    print(f"API key for {name} (shown once, send it to them privately):\n{key}")


def main(argv: list[str] | None = None, database: Database | None = None,
         fetcher: PageFetcher | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.clients")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show all clients and their channels")
    for command, text in (("add", "create a client and its key"),
                          ("new-key", "replace a client's key"),
                          ("disable", "stop a client's access"),
                          ("enable", "restore a client's access"),
                          ("limit", "change how many channels a client may have"),
                          ("assign", "add a channel to a client's list"),
                          ("unassign", "remove a channel from a client's list")):
        sub = commands.add_parser(command, help=text)
        sub.add_argument("name")
        if command == "add":
            sub.add_argument("--limit", type=int, default=10, help="most channels, 0 for unlimited (default 10)")
        if command == "limit":
            sub.add_argument("number", type=int)
        if command in ("assign", "unassign"):
            sub.add_argument("channel", help="URL, @handle or UC... ID; unassign needs the ID")
    args = parser.parse_args(argv)

    database = database or Database(settings.database_url)
    database.create_tables()
    service = RefreshService(
        database,
        fetcher or PageFetcher(settings.user_agent, settings.request_timeout, settings.request_delay),
        settings)

    with database.session() as session:
        if args.command == "list":
            for client in session.scalars(select(Client).order_by(Client.name)):
                rows = session.execute(
                    select(Channel.name, Channel.channel_id).join(
                        ClientChannel, ClientChannel.channel_pk == Channel.id)
                    .where(ClientChannel.client_id == client.id).order_by(func.lower(Channel.name))).all()
                state = "active" if client.active else "disabled"
                limit = client.max_channels or "unlimited"
                print(f"{client.name} ({state}, {len(rows)}/{limit} channels)")
                for name, channel_id in rows:
                    print(f"    {channel_id}  {name}")
            return
        if args.command == "add":
            if session.scalar(select(Client).where(Client.name == args.name)):
                sys.exit(f"{args.name!r} already exists.")
            client = Client(name=args.name, max_channels=args.limit)
            key = issue_key(client)
            session.add(client)
            session.commit()
            _show_key(args.name, key)
            return
        client = _find(session, args.name)
        if args.command == "new-key":
            key = issue_key(client)
            session.commit()
            _show_key(client.name, key)
        elif args.command in ("disable", "enable"):
            client.active = args.command == "enable"
            session.commit()
            print(f"{client.name}: {args.command}d")
        elif args.command == "limit":
            client.max_channels = args.number
            session.commit()
            print(f"{client.name}: limit {args.number or 'unlimited'}")

    if args.command == "assign":
        try:
            channel = service.add_channel(args.channel, client.id)
        except (InvalidChannelURL, DuplicateChannel, LimitReached, YouTubeError) as error:
            sys.exit(str(error))
        print(f"{client.name} now has {channel.name}")
    elif args.command == "unassign":
        if not service.remove_client_channel(client.id, args.channel):
            sys.exit("That channel ID is not in their list.")
        print("Removed.")


if __name__ == "__main__":
    main()
