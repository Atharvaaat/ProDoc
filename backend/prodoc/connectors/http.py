"""HTTP(S) URL import with an SSRF guard: only http/https, every hop's host must resolve to public
addresses (unless PRODOC_ALLOW_PRIVATE_URLS), redirects are followed manually and re-checked, the body
is streamed with a hard size cap, and HTML pages are refused.

Residual risk: the host is resolved for the check and again by the HTTP client (DNS rebinding window).
Deployments that need a hard guarantee should also egress through a proxy that blocks private ranges."""

import asyncio
import ipaddress
import mimetypes
import re
import socket
from dataclasses import dataclass
from email.message import Message
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

import httpx

from prodoc.connectors.base import ConnectorError, DataConnector, RemoteObject
from prodoc.core.config import get_settings

# Test hook: an httpx transport (e.g. httpx.MockTransport) used instead of the network.
TRANSPORT: httpx.AsyncBaseTransport | None = None
MAX_REDIRECTS = 5
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
BLOCKED_TYPES = ("text/html", "application/xhtml+xml", "text/javascript", "application/javascript")


def resolve_host(host: str) -> list[str]:
    """All addresses a hostname resolves to (monkeypatched in tests)."""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({i[4][0] for i in infos})


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ConnectorError("Only http:// and https:// URLs can be imported.", 400)
    if not parts.hostname:
        raise ConnectorError("URL has no host.", 400)
    if parts.username or parts.password:
        raise ConnectorError("Credentials in URLs are not allowed.", 400)
    if get_settings().allow_private_urls:
        return url
    host = parts.hostname
    try:
        ips = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            ips = await asyncio.to_thread(resolve_host, host)
        except (OSError, UnicodeError) as e:
            raise ConnectorError(f"Can't resolve host '{host}': {e}", 422) from None
    if not ips or not all(_is_public(ip) for ip in ips):
        raise ConnectorError(f"URL host '{host}' resolves to a private, loopback or reserved address — blocked.",
                             403)
    return url


def redact_url(url: str) -> str:
    """URL without query/fragment/userinfo (signed URLs carry tokens) — safe to store."""
    p = urlsplit(url)
    netloc = p.hostname or ""
    if p.port:
        netloc += f":{p.port}"
    return urlunsplit((p.scheme, netloc, p.path, "", ""))


def _filename(url: str, headers: httpx.Headers, content_type: str) -> str:
    name = ""
    cd = headers.get("content-disposition")
    if cd:
        m = Message()
        m["content-disposition"] = cd
        name = m.get_filename() or ""
    if not name:
        name = PurePosixPath(unquote(urlsplit(url).path)).name
    name = re.sub(r"[\x00-\x1f]", "", name).strip() or "download"
    if not PurePosixPath(name).suffix:
        ext = mimetypes.guess_extension(content_type) if content_type else None
        if ext:
            name += ext
    return name


@dataclass
class Fetched:
    data: bytes
    filename: str
    content_type: str
    url: str  # final URL after redirects


async def fetch(url: str, max_bytes: int, headers: dict[str, str] | None = None,
                auth_origin: tuple[str, str] | None = None) -> Fetched:
    """GET a URL safely. `headers` (e.g. Authorization) are only sent while on `auth_origin` (scheme, netloc)."""
    async with httpx.AsyncClient(transport=TRANSPORT, timeout=TIMEOUT, follow_redirects=False) as client:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            await check_url(current)
            p = urlsplit(current)
            send = headers if headers and auth_origin == (p.scheme, p.netloc) else None
            try:
                async with client.stream("GET", current, headers=send) as resp:
                    if resp.is_redirect:
                        loc = resp.headers.get("location")
                        if not loc:
                            raise ConnectorError("Redirect without a Location header.", 502)
                        current = urljoin(current, loc)
                        continue
                    if resp.status_code >= 400:
                        raise ConnectorError(f"Remote server answered HTTP {resp.status_code}.", 422)
                    ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if ctype in BLOCKED_TYPES:
                        raise ConnectorError(f"URL returned a web page ({ctype}), not a document.", 415)
                    length = resp.headers.get("content-length")
                    if length and length.isdigit() and int(length) > max_bytes:
                        raise ConnectorError("File too large", 413)
                    buf = bytearray()
                    async for chunk in resp.aiter_bytes():
                        buf += chunk
                        if len(buf) > max_bytes:
                            raise ConnectorError("File too large", 413)
                    return Fetched(bytes(buf), _filename(current, resp.headers, ctype),
                                   ctype or "application/octet-stream", current)
            except httpx.HTTPError as e:
                raise ConnectorError(f"Fetch failed: {type(e).__name__}: {e}", 422) from None
        raise ConnectorError("Too many redirects.", 422)


class HttpConnector(DataConnector):
    """A web origin as a connection: import keys are absolute URLs or paths joined to `base_url`.
    An optional `authorization` secret is sent as the Authorization header, only to that origin."""

    provider = "http"
    can_browse = False

    def __init__(self, base_url: str | None = None, authorization: str | None = None):
        self.base_url = base_url or None
        if self.base_url:
            p = urlsplit(self.base_url)
            if p.scheme not in ("http", "https") or not p.hostname:
                raise ConnectorError("'base_url' must be an http(s) URL.")
        self.authorization = authorization

    def url_for(self, key: str) -> str:
        if self.base_url:
            url = urljoin(self.base_url, key)
            b, u = urlsplit(self.base_url), urlsplit(url)
            if (b.scheme, b.netloc) != (u.scheme, u.netloc):
                raise ConnectorError(f"'{key}' is outside this connection's base URL.", 400)
            return url
        if not urlsplit(key).scheme:
            raise ConnectorError("This HTTP connection has no base_url — import absolute URLs.", 400)
        return key

    async def list_objects(self, prefix=None, limit=1000) -> tuple[list[RemoteObject], bool]:
        raise ConnectorError("HTTP connections can't be browsed — import URLs directly.", 400)

    async def fetch(self, key: str, max_bytes: int) -> Fetched:
        origin, headers = None, None
        if self.base_url and self.authorization:
            b = urlsplit(self.base_url)
            origin, headers = (b.scheme, b.netloc), {"Authorization": self.authorization}
        return await fetch(self.url_for(key), max_bytes, headers, origin)

    async def read(self, key, max_bytes):
        return (await self.fetch(key, max_bytes)).data

    async def _check(self):
        if not self.base_url:
            return "No base URL configured — absolute URLs will be imported on demand"
        await check_url(self.base_url)
        async with httpx.AsyncClient(transport=TRANSPORT, timeout=TIMEOUT, follow_redirects=False) as client:
            try:
                r = await client.head(self.base_url)
            except httpx.HTTPError as e:
                raise ConnectorError(f"{type(e).__name__}: {e}") from None
        if r.status_code >= 500:
            raise ConnectorError(f"HTTP {r.status_code}")
        return f"HTTP {r.status_code}"
