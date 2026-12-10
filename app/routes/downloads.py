"""Download the developer documentation from the API Docs page."""
import io
import json
import zipfile
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException, Request, Response

from app.config import BASE_DIR
from app.services.api_guide import ENDPOINTS

router = APIRouter(prefix="/developers/download", include_in_schema=False)

DOCS = BASE_DIR / "developer-docs"
PLACEHOLDER = "https://YOUR-LIVE-SERVER"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _server(request: Request) -> str:
    """This server's address, unless it is only a local one that clients could not use."""
    if request.url.hostname in ("localhost", "127.0.0.1", "::1"):
        return PLACEHOLDER
    return str(request.base_url).rstrip("/")


def _markdown(server: str) -> bytes:
    parts = [(DOCS / name).read_text(encoding="utf-8")
             for name in ("README.md", "API_REFERENCE.md", "INTEGRATION_GUIDE.md")]
    parts[0] = parts[0].split("## Files in this folder")[0]
    text = "\n\n".join(part.strip() for part in parts) + "\n"
    text = text.replace("[INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md)", "The integration guide below")
    return text.replace(PLACEHOLDER, server).encode()


def _docx(server: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(DOCS / "LIVE-API-Developer-Guide.docx") as source, \
            zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item)
            if item.filename == "word/document.xml":
                content = content.replace(PLACEHOLDER.encode(), escape(server).encode())
            target.writestr(item, content)
    return buffer.getvalue()


def _openapi(server: str) -> bytes:
    return (DOCS / "openapi.json").read_text(encoding="utf-8").replace(PLACEHOLDER, server).encode()


def _postman(server: str) -> bytes:
    items = []
    for endpoint in ENDPOINTS:
        params = endpoint["params"]
        path = [f":{p[1:-1]}" if p.startswith("{") else p for p in endpoint["path"].strip("/").split("/")]
        query = [{"key": p["name"], "value": p["example"], "description": p["text"],
                  "disabled": not p["example"]} for p in params if p["in"] == "query"]
        raw = "{{baseUrl}}/" + "/".join(path)
        enabled = "&".join(f"{q['key']}={q['value']}" for q in query if not q["disabled"])
        request = {
            "method": endpoint["method"], "description": endpoint["text"], "header": [],
            "url": {
                "raw": raw + (f"?{enabled}" if enabled else ""), "host": ["{{baseUrl}}"], "path": path,
                "query": query,
                "variable": [{"key": p["name"], "value": "", "description": p["text"]}
                             for p in params if p["in"] == "path"],
            },
        }
        body = {p["name"]: p["example"] for p in params if p["in"] == "body"}
        if body:
            request["header"] = [{"key": "Content-Type", "value": "application/json"}]
            request["body"] = {"mode": "raw", "raw": json.dumps(body, indent=2),
                               "options": {"raw": {"language": "json"}}}
        items.append({"name": endpoint["title"], "request": request})
    collection = {
        "info": {"name": "LIVE API",
                 "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "auth": {"type": "apikey", "apikey": [{"key": "key", "value": "X-API-Key"},
                                              {"key": "value", "value": "{{apiKey}}"},
                                              {"key": "in", "value": "header"}]},
        "variable": [{"key": "baseUrl", "value": f"{server}/api/v1"}, {"key": "apiKey", "value": ""}],
        "item": items,
    }
    return json.dumps(collection, indent=2).encode()


def _files(server: str) -> dict:
    """kind -> (file name, content type, how to build it)."""
    return {
        "docx": ("LIVE-API-Developer-Guide.docx", DOCX, lambda: _docx(server)),
        "markdown": ("LIVE-API-Guide.md", "text/markdown; charset=utf-8", lambda: _markdown(server)),
        "postman": ("LIVE-API.postman_collection.json", "application/json", lambda: _postman(server)),
        "openapi": ("LIVE-API-openapi.json", "application/json", lambda: _openapi(server)),
    }


@router.get("/{kind}")
def download(kind: str, request: Request):
    files = _files(_server(request))
    try:
        if kind == "zip":
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, _type, build in files.values():
                    archive.writestr(name, build())
            name, media_type, content = "LIVE-API-docs.zip", "application/zip", buffer.getvalue()
        elif kind in files:
            name, media_type, build = files[kind]
            content = build()
        else:
            raise HTTPException(404, "No such download.")
    except FileNotFoundError:
        raise HTTPException(404, "The developer-docs folder is missing on this server.")
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
