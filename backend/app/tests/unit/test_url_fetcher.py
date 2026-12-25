"""SSRF protection for URL imports."""

from __future__ import annotations

import socket
from typing import Any

import anyio
import pytest

from app.services.url_fetcher import UnsafeUrlError, validate_public_url


def fake_resolver(address: str) -> Any:
    async def getaddrinfo(host: str, port: int, **_: Any) -> list[Any]:
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (address, port))]

    return getaddrinfo


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "192.168.0.10",
        "169.254.169.254",
        "::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",  # noqa: S104
    ],
)
async def test_private_addresses_are_blocked(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    monkeypatch.setattr(anyio, "getaddrinfo", fake_resolver(address))
    with pytest.raises(UnsafeUrlError):
        await validate_public_url("http://internal.example/")


async def test_public_address_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anyio, "getaddrinfo", fake_resolver("93.184.216.34"))
    await validate_public_url("https://example.com/page")


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://example.com/x", "http://user:pw@example.com/", "http:///x"]
)
async def test_bad_urls_are_rejected(url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        await validate_public_url(url)
