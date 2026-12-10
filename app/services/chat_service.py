"""Live chat: embed only today, with a seam for an authorised collector later.

The embedded chat is a cross-origin iframe. This application cannot read its messages
and stores none.
"""
from typing import Protocol
from urllib.parse import urlencode


class ChatCollector(Protocol):
    """Implement this against an authorised source to add chat collection."""

    def start(self, video_id: str) -> None: ...

    def stop(self, video_id: str) -> None: ...


def embed_url(video_id: str, embed_domain: str) -> str:
    """YouTube's official chat embed. embed_domain must match the page's hostname."""
    return "https://www.youtube.com/live_chat?" + urlencode(
        {"v": video_id, "embed_domain": embed_domain})
