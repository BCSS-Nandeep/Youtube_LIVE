"""Database engine and sessions. SQLAlchemy keeps a PostgreSQL move to a URL change."""
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


class Database:
    def __init__(self, url: str):
        parsed = make_url(url)
        is_sqlite = parsed.get_backend_name() == "sqlite"
        options = {}
        if is_sqlite:
            options["connect_args"] = {"check_same_thread": False, "timeout": 30}
            if parsed.database and parsed.database != ":memory:":
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, **options)
        if is_sqlite:
            @event.listens_for(self.engine, "connect")
            def _pragmas(connection, _record):
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("PRAGMA journal_mode=WAL")
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def create_tables(self) -> None:
        from app import models  # noqa: F401  (registers the tables)
        Base.metadata.create_all(self.engine)
        self._add_missing_columns()

    def _add_missing_columns(self) -> None:
        """Upgrade older databases in place. Only ever adds nullable columns."""
        inspector = inspect(self.engine)
        with self.engine.begin() as connection:
            for table in Base.metadata.sorted_tables:
                existing = {c["name"] for c in inspector.get_columns(table.name)}
                for column in table.columns:
                    if column.name not in existing and column.nullable:
                        kind = column.type.compile(self.engine.dialect)
                        connection.execute(text(
                            f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}"))

    def session(self) -> Session:
        return self._sessions()
