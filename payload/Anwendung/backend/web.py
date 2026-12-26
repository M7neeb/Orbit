"""ORBIT on the internet: which addresses it may load, what it reads from a page, and searching."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import urllib.request
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import urljoin, urlsplit

import httpx

from . import net

OWN_NETWORK = "This address is in your own network. ORBIT does not open it."
MAX_BYTES = 3_000_000
PAGE_SECONDS = 10.0
MAX_REDIRECTS = 5
MAX_QUERY = 200
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

class WebError(Exception):
    pass


def allowed_hosts() -> set[str]:
    # Only for the tests, whose stand-in websites run on this machine.
    return {h.strip().lower() for h in os.environ.get("ORBIT_WEB_ALLOW_HOSTS", "").split(",") if h.strip()}


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def check_url(url: str, resolve=None) -> str:
    """The address as ORBIT will load it, or WebError when it must not be loaded."""
    url = url.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise WebError("This is not a web address.")
    host = parts.hostname.lower()
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    if f"{host}:{port}" in allowed_hosts():
        return url
    try:
        found = (resolve or socket.getaddrinfo)(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        raise WebError(f"The page {host} does not exist or cannot be reached.") from None
    if not found or not all(_public(entry[4][0]) for entry in found):
        raise WebError(OWN_NETWORK)
    return url


def _connected_outside(response: httpx.Response, url: str) -> bool:
    """The address the page really came from. A name can answer the check with a public address and the
    connection a moment later with 127.0.0.1; looking at the open connection catches that."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if f"{host}:{parts.port or (443 if parts.scheme == 'https' else 80)}" in allowed_hosts():
        return True
    proxies = urllib.request.getproxies_environment()
    if (proxies.get(parts.scheme) or proxies.get("all")) and not urllib.request.proxy_bypass_environment(host):
        return True  # the proxy connects to the site, not ORBIT
    stream = response.extensions.get("network_stream")
    peer = stream.get_extra_info("server_addr") if stream else None
    return bool(peer) and _public(peer[0])


def fetch(url: str, max_bytes: int = MAX_BYTES) -> tuple[str, str]:
    """Loads a page; every redirect is checked again, so a public page cannot lead into the home network."""
    url = check_url(url)
    with httpx.Client(timeout=PAGE_SECONDS, verify=net.tls(), follow_redirects=False, headers={"User-Agent": USER_AGENT,
                      "Accept-Language": "de-DE,de;q=0.9,en;q=0.6"}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                with client.stream("GET", url) as response:
                    if not _connected_outside(response, url):
                        raise WebError(OWN_NETWORK)
                    if response.is_redirect and response.headers.get("location"):
                        url = check_url(urljoin(url, response.headers["location"]))
                        continue
                    if response.status_code >= 400:
                        raise WebError(f"The page does not answer (HTTP {response.status_code}).")
                    kind = response.headers.get("content-type", "text/html").lower()
                    if "html" not in kind and "xml" not in kind and not kind.startswith("text/"):
                        raise WebError("This is a file, not a web page.")
                    body = b""
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > max_bytes:
                            break
                    return url, body.decode(response.encoding or "utf-8", "replace")
            except httpx.HTTPError as exc:
                raise WebError(f"The page does not load ({type(exc).__name__}).") from None
    raise WebError("The page redirects too often.")


def _guarded(method: str, url: str, headers: Optional[dict], json_body, max_bytes: int, resolve=None,
             allow=None, cut: bool = False) -> tuple[int, str, bytes]:
    """One request under the same rules as fetch: checked address, checked connection, checked redirects.
    Only GET follows redirects; a POST that is sent somewhere else is not repeated there. Headers go only to
    the first host, and allow, when given, must accept every address on the way. With cut, a long answer is
    shortened to max_bytes instead of refused."""
    url = check_url(url, resolve)
    first_host = urlsplit(url).netloc.lower()
    with httpx.Client(timeout=PAGE_SECONDS, verify=net.tls(), follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                with client.stream(method, url, headers=headers or {}, json=json_body) as response:
                    if not _connected_outside(response, url):
                        raise WebError(OWN_NETWORK)
                    if response.is_redirect and response.headers.get("location") and method == "GET":
                        url = check_url(urljoin(url, response.headers["location"]), resolve)
                        if allow and not allow(url):
                            raise WebError("The page redirects to an address that is not allowed.")
                        if urlsplit(url).netloc.lower() != first_host:
                            headers = None
                        continue
                    body = b""
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > max_bytes:
                            if not cut:
                                raise WebError("The file is too large.")
                            body = body[:max_bytes]
                            break
                    return response.status_code, response.encoding or "utf-8", body
            except httpx.HTTPError as exc:
                raise WebError(f"The page does not load ({type(exc).__name__}).") from None
    raise WebError("The page redirects too often.")


def request(url: str, method: str = "GET", headers: Optional[dict] = None, json_body=None, max_bytes: int = 200_000,
            resolve=None, allow=None) -> tuple[int, str]:
    """A request a skill may make: GET or POST, own headers, JSON; the answer as text, cut to max_bytes."""
    method = method.upper()
    if method not in ("GET", "POST"):
        raise WebError("Only GET and POST are allowed.")
    if allow and not allow(check_url(url, resolve)):
        raise WebError("This address is not allowed.")
    status, encoding, body = _guarded(method, url, headers, json_body if method == "POST" else None, max_bytes, resolve,
                                      allow=allow, cut=True)
    return status, body.decode(encoding, "replace")


def download(url: str, max_bytes: int) -> bytes:
    status, _, body = _guarded("GET", url, None, None, max_bytes)
    if status >= 400:
        raise WebError(f"The download does not work (HTTP {status}).")
    return body


def _web_link(href: Optional[str], base: str) -> Optional[str]:
    if not href:
        return None
    full = urljoin(base, href.strip())
    return full if urlsplit(full).scheme in ("http", "https") else None


def _runs(element: ET.Element, base: str) -> list[dict]:
    runs: list[dict] = []

    def add(text: Optional[str], href: Optional[str] = None):
        if not text:
            return
        if not href and runs and "href" not in runs[-1]:
            runs[-1]["text"] += text
        else:
            runs.append({"text": text, **({"href": href} if href else {})})

    add(element.text)
    for child in element:
        if child.tag == "ref":
            add("".join(child.itertext()), _web_link(child.get("target"), base))
        else:
            add("".join(child.itertext()))
        add(child.tail)
    for run in runs:
        run["text"] = re.sub(r"\s+", " ", run["text"])
    if runs:
        runs[0]["text"] = runs[0]["text"].lstrip()
        runs[-1]["text"] = runs[-1]["text"].rstrip()
    return [r for r in runs if r["text"]]


def read_page(html: str, url: str) -> dict:
    """Title, plain text and reading-view blocks. Nothing of the page's own HTML or scripts survives."""
    import trafilatura

    page = {"url": url, "title": "", "text": "", "blocks": []}
    xml = trafilatura.extract(html, url=url, output_format="xml", include_links=True, include_images=True,
                              include_formatting=False, favor_recall=True, with_metadata=True)
    if not xml:
        return page
    doc = ET.fromstring(xml)
    page["title"] = (doc.get("title") or "").strip()
    main = doc.find("main")
    blocks: list[dict] = []
    for element in (main if main is not None else []):
        if element.tag == "head":
            blocks.append({"t": "h", "runs": _runs(element, url)})
        elif element.tag == "p":
            blocks.append({"t": "p", "runs": _runs(element, url)})
        elif element.tag == "quote":
            blocks.append({"t": "quote", "runs": _runs(element, url)})
        elif element.tag == "list":
            blocks.extend({"t": "li", "runs": _runs(item, url)} for item in element.findall("item"))
        elif element.tag == "graphic":
            src = _web_link(element.get("src"), url)
            if src:
                blocks.append({"t": "img", "src": src, "alt": element.get("alt") or ""})
    page["blocks"] = [b for b in blocks if b["t"] == "img" or b["runs"]]
    page["text"] = "\n\n".join("".join(r["text"] for r in b["runs"]) for b in page["blocks"] if b["t"] != "img")
    return page


def search(query: str, limit: int = 8) -> list[dict]:
    """Search results from DuckDuckGo: title, url, snippet."""
    fake = os.environ.get("ORBIT_SEARCH_API")
    try:
        if fake:
            raw = httpx.get(fake.rstrip("/") + "/search", params={"q": query}, timeout=PAGE_SECONDS, verify=net.tls()).raise_for_status().json()
        else:
            from ddgs import DDGS
            raw = DDGS().text(query, region="de-de", safesearch="moderate", max_results=limit)
    except Exception as exc:
        raise WebError(f"The search does not work right now ({type(exc).__name__}).") from None
    results = []
    for item in raw or []:
        link = _web_link(item.get("href") or item.get("url"), "https://duckduckgo.com/")
        if link:
            results.append({"title": (item.get("title") or "").strip(), "url": link, "snippet": (item.get("body") or item.get("snippet") or "").strip()})
    return results[:limit]


def page_name(page: dict) -> str:
    return page.get("title") or urlsplit(page["url"]).hostname or page["url"]


SOURCES_TEXT = re.compile(r"\n\nQuellen:\n(?:\d+\. .* – https?://\S+(?:\n|$))+$")
SOURCE_LINE = re.compile(r"^\d+\. (.*) – (https?://\S+)$", re.M)
