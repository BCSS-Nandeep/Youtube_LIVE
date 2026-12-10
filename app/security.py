"""The owner's pages and routes show everything, so they are for the owner only.

/api/v1 has its own client keys. With ADMIN_PASSWORD set, everything else asks for it.
Without it, everything else answers only to this computer.
"""
import base64
import binascii
import hmac
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import PlainTextResponse

OPEN_PREFIXES = ("/api/v1/", "/static/")
LOCAL = {"127.0.0.1", "::1", "localhost"}


def _password_matches(header: str, password: str) -> bool:
    scheme, _, encoded = header.partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True).decode().partition(":")[2]
    except (binascii.Error, UnicodeDecodeError):
        return False
    return hmac.compare_digest(given.encode(), password.encode())


def _from_this_computer(request: Request) -> bool:
    forwarded = "x-forwarded-for" in request.headers or "forwarded" in request.headers
    return (not forwarded and request.client is not None and request.client.host in LOCAL
            and request.url.hostname in LOCAL)


async def admin_guard(request: Request, call_next):
    if not request.url.path.startswith(OPEN_PREFIXES):
        password = request.app.state.settings.admin_password
        if password:
            if not _password_matches(request.headers.get("authorization", ""), password):
                return PlainTextResponse("Password needed.", 401,
                                         {"WWW-Authenticate": 'Basic realm="LIVE admin"'})
        elif not _from_this_computer(request):
            return PlainTextResponse("Set ADMIN_PASSWORD to use this from another computer.", 403)
        # Another website must not act with the password the browser remembers.
        origin = request.headers.get("origin")
        if (request.method not in ("GET", "HEAD") and origin
                and urlparse(origin).netloc != request.headers.get("host")):
            return PlainTextResponse("Request from another site refused.", 403)
    return await call_next(request)
