"""What every connection shares: the trusted certificates going out, and sending no more than needed coming in."""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import ssl
from functools import lru_cache

import httpx
from fastapi import Request, Response

# The app asks for these again and again, mostly to hear that nothing has changed.
ASKED_OFTEN = {"/api/plan", "/api/brain"}
PACKED = ("application/json", "text/html", "text/css", "text/javascript", "application/javascript", "image/svg+xml")
TOO_SMALL = 1500


@lru_cache(maxsize=1)
def tls() -> ssl.SSLContext:
    """Reading the certificates takes a third of a second on Windows, and httpx does it again for every client."""
    return httpx.create_ssl_context()


async def lighter(request: Request, response: Response, away: bool) -> Response:
    """Sends a long list only when it has changed, and packs what goes to a phone. Live answers pass through untouched."""
    kind = response.headers.get("content-type", "").split(";")[0]
    often = request.method == "GET" and request.url.path in ASKED_OFTEN
    pack = (away and request.method != "HEAD" and kind in PACKED and "content-encoding" not in response.headers
            and "gzip" in request.headers.get("accept-encoding", "") and int(response.headers.get("content-length", 0)) >= TOO_SMALL)
    if response.status_code != 200 or not (often or pack):
        return response
    body = b"".join([part async for part in response.body_iterator])
    headers = response.headers.mutablecopy()
    if often:
        headers["etag"] = tag = f'"{hashlib.sha256(body).hexdigest()[:20]}"'
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers={"etag": tag})
    if pack:
        body = await asyncio.to_thread(gzip.compress, body, 6)
        headers["content-encoding"] = "gzip"
        headers["vary"] = "Accept-Encoding"
    del headers["content-length"]
    sent = Response(body, status_code=200)
    headers["content-length"] = str(len(body))
    sent.raw_headers = headers.raw
    return sent
