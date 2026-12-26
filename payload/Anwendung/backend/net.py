"""One set of trusted certificates for every connection ORBIT opens."""
from __future__ import annotations

import ssl
from functools import lru_cache

import httpx


@lru_cache(maxsize=1)
def tls() -> ssl.SSLContext:
    """Reading the certificates takes a third of a second on Windows, and httpx does it again for every client."""
    return httpx.create_ssl_context()
