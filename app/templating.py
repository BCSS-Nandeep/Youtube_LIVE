from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from app.models import Stream
from app.utils.timeutil import elapsed, iso_z

APP_DIR = Path(__file__).resolve().parent


def _sidebar(request: Request) -> dict:
    """Live stream count shown in the sidebar on every page (cached data only)."""
    with request.app.state.db.session() as session:
        count = session.scalar(
            select(func.count()).select_from(Stream).where(Stream.status == "LIVE"))
    return {"nav_live": count}


templates = Jinja2Templates(directory=APP_DIR / "templates", context_processors=[_sidebar])
templates.env.filters["isoz"] = iso_z
templates.env.filters["elapsed"] = elapsed


def asset(path: str) -> str:
    """Address of a static file that changes when the file does."""
    return f"/static/{path}?v={int((APP_DIR / 'static' / path).stat().st_mtime)}"


templates.env.globals["asset"] = asset
