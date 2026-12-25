"""Fetch a user-supplied URL without letting it reach internal services (SSRF).

Every hop, including redirects, must resolve only to public IP addresses. A DNS
rebinding race between the check and the connection remains theoretically possible;
deployments that need a hard guarantee should also route egress through a proxy
that blocks private ranges.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import anyio
import httpx

from app.core.errors import BadRequestError

USER_AGENT = "TextraDocBot/0.1 (+document ingestion)"
MAX_REDIRECTS = 5


class UnsafeUrlError(BadRequestError):
    """The URL points somewhere we refuse to fetch."""

    code = "unsafe_url"
    default_message = "This URL cannot be fetched."


class UrlFetchError(BadRequestError):
    """The URL could not be fetched."""

    code = "url_fetch_failed"
    default_message = "Could not fetch the URL."


@dataclass(frozen=True, slots=True)
class FetchedUrl:
    """Response body and the URL it finally came from."""

    url: str
    content_type: str
    data: bytes


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def validate_public_url(url: str) -> None:
    """Allow only http(s) URLs whose host resolves exclusively to public addresses.

    Raises:
        UnsafeUrlError: bad scheme, embedded credentials, or a private/loopback/
            link-local/reserved address (e.g. 127.0.0.1, 10.0.0.0/8, 169.254.169.254).
    """
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise UnsafeUrlError("Only http and https URLs are supported.")
    if parts.username or parts.password:
        raise UnsafeUrlError("URLs with embedded credentials are not allowed.")
    host = parts.hostname
    if not host:
        raise UnsafeUrlError("The URL has no host.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as exc:
        raise UnsafeUrlError("The URL's host could not be resolved.") from exc
    if not infos or not all(_is_public(str(info[4][0])) for info in infos):
        raise UnsafeUrlError("URLs that point to private or local addresses are not allowed.")


async def fetch_url(url: str, *, timeout: float, max_bytes: int) -> FetchedUrl:  # noqa: ASYNC109 (httpx per-request timeout)
    """GET ``url`` with manual, re-validated redirects and a hard size cap.

    Raises:
        UnsafeUrlError: if any hop is not a public address.
        UrlFetchError: on network errors, HTTP errors, oversize bodies or redirect loops.
    """
    current = url
    try:
        async with httpx.AsyncClient(
            follow_redirects=False, timeout=timeout, headers={"User-Agent": USER_AGENT}
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await validate_public_url(current)
                async with client.stream("GET", current) as response:
                    if response.is_redirect:
                        current = urljoin(current, response.headers.get("location", ""))
                        continue
                    if response.status_code >= 400:
                        raise UrlFetchError(f"The page returned HTTP {response.status_code}.")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            raise UrlFetchError("The page is too large to import.")
                    content_type = response.headers.get("content-type", "")
                    return FetchedUrl(
                        url=str(response.url),
                        content_type=content_type.split(";")[0].strip().lower(),
                        data=bytes(body),
                    )
    except httpx.HTTPError as exc:
        raise UrlFetchError("Could not fetch the URL.") from exc
    raise UrlFetchError("The URL redirected too many times.")
