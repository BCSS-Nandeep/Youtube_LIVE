"""LIVE: one FastAPI service serving the pages, static files and API."""
import asyncio
import contextlib
import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import Settings, settings as default_settings
from app.database import Database
from app.routes import api_v1, channels, dashboard, streams
from app.services.refresh_service import RefreshService
from app.services.youtube_page import PageFetcher
from app.templating import APP_DIR

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(settings: Settings = default_settings,
               fetcher: PageFetcher | None = None) -> FastAPI:
    database = Database(settings.database_url)
    database.create_tables()
    fetcher = fetcher or PageFetcher(settings.user_agent, settings.request_timeout,
                                     settings.request_delay)
    service = RefreshService(database, fetcher, settings)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(service.run_forever()) if settings.background_refresh else None
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="LIVE – YouTube Live Monitor", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = database
    app.state.refresh_service = service
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    app.include_router(dashboard.router)
    app.include_router(channels.router)
    app.include_router(streams.router)
    app.include_router(api_v1.router)
    return app


app = create_app()
