"""Polite fetching of public YouTube pages and extraction of their embedded JSON.

Only channel and watch pages are requested. If YouTube rate limits or challenges us
we stop and back off; nothing here tries to get around a block.
"""
import json
import re
import threading
import time
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

YOUTUBE = "https://www.youtube.com"
INITIAL_COOLDOWN = 15 * 60
MAX_COOLDOWN = 2 * 60 * 60


class YouTubeError(Exception):
    """Base class. The message is safe to show to the user."""


class PageNotFound(YouTubeError):
    pass


class AccessBlocked(YouTubeError):
    """Rate limit, CAPTCHA, consent wall or 403."""


class FetchFailed(YouTubeError):
    pass


class PageFormatError(YouTubeError):
    pass


class PageFetcher:
    def __init__(self, user_agent: str, timeout: int, delay: float,
                 session: requests.Session | None = None):
        self.timeout = timeout
        self.delay = delay
        self._session = session or requests.Session()
        self._headers = {"User-Agent": user_agent, "Accept-Language": "en-US,en;q=0.9"}
        self._lock = threading.Lock()
        self._last_request = 0.0
        self._blocked_until = 0.0
        self._cooldown = INITIAL_COOLDOWN

    def blocked_seconds(self) -> int:
        return max(0, int(self._blocked_until - time.monotonic()))

    def get(self, url: str) -> str:
        with self._lock:  # one request at a time, spaced out
            remaining = self.blocked_seconds()
            if remaining:
                raise AccessBlocked(
                    f"Paused after YouTube refused automated access. Retrying in about "
                    f"{remaining // 60 + 1} min."
                )
            wait = self.delay - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                response = self._session.get(url, headers=self._headers, timeout=self.timeout)
            except requests.Timeout as error:
                raise FetchFailed("YouTube did not respond in time.") from error
            except requests.RequestException as error:
                raise FetchFailed("Could not connect to YouTube.") from error
            finally:
                self._last_request = time.monotonic()
                self._session.cookies.clear()
            return self._check(response)

    def _check(self, response: requests.Response) -> str:
        final = urlparse(response.url)
        host = final.hostname or ""
        if response.status_code == 429 or final.path.startswith("/sorry"):
            self._block("YouTube is rate limiting this server (CAPTCHA or HTTP 429).")
        if response.status_code == 403:
            self._block("YouTube refused access (HTTP 403).")
        if host.startswith("consent."):
            self._block("YouTube returned a cookie consent page instead of the content.")
        if response.status_code == 404:
            raise PageNotFound("YouTube has no page at that address.")
        if response.status_code >= 400:
            raise FetchFailed(f"YouTube returned HTTP {response.status_code}.")
        if host != "youtube.com" and not host.endswith(".youtube.com"):
            raise FetchFailed("YouTube redirected to an unexpected site.")
        self._cooldown = INITIAL_COOLDOWN
        return response.text

    def _block(self, reason: str):
        self._blocked_until = time.monotonic() + self._cooldown
        minutes = self._cooldown // 60
        self._cooldown = min(self._cooldown * 2, MAX_COOLDOWN)
        raise AccessBlocked(f"{reason} Requests are paused for {minutes} minutes.")


def extract_embedded_json(html: str, variable: str, element_id: str) -> dict | None:
    """Read page data in either of the two layouts YouTube serves.

    1. ``var ytInitialData = {...};``
    2. ``<script type="application/json" id="yt-initial-data">{...}</script>``
    """
    pattern = r'(?:var\s+{0}|window\[["\']{0}["\']\])\s*=\s*(?=\{{)'.format(re.escape(variable))
    match = re.search(pattern, html)
    if match:
        try:
            return json.JSONDecoder().raw_decode(html, match.end())[0]
        except json.JSONDecodeError:
            pass
    tag = BeautifulSoup(html, "html.parser").find("script", id=element_id)
    if tag and tag.string:
        try:
            return json.loads(tag.string)
        except json.JSONDecodeError:
            return None
    return None


def initial_data(html: str) -> dict | None:
    return extract_embedded_json(html, "ytInitialData", "yt-initial-data")


def player_response(html: str) -> dict | None:
    return extract_embedded_json(html, "ytInitialPlayerResponse", "yt-initial-player-response")
