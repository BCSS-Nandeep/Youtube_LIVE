"""Application settings, read from environment variables (and an optional .env)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int, minimum: int) -> int:
    try:
        return max(minimum, int(os.getenv(name, default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    background_refresh: bool
    refresh_interval: int
    request_delay: int
    request_timeout: int
    max_detail_requests: int
    manual_refresh_cooldown: int
    user_agent: str
    live_update_interval: int = 60
    admin_password: str = ""
    log_dir: Path | None = None  # None: log to the terminal only


def load_settings() -> Settings:
    """Only the values a deployment may need to change come from the environment."""
    return Settings(
        database_url=f"sqlite:///{BASE_DIR / 'data' / 'live.db'}",
        refresh_interval=_int("REFRESH_INTERVAL_SECONDS", 180, minimum=120),
        admin_password=os.getenv("ADMIN_PASSWORD", "").strip(),
        background_refresh=True,
        log_dir=BASE_DIR / "logs",
        request_delay=2,
        request_timeout=20,
        max_detail_requests=5,
        manual_refresh_cooldown=30,
        live_update_interval=60,
        user_agent="Mozilla/5.0 (compatible; LiveMonitor/1.0)",
    )


settings = load_settings()
