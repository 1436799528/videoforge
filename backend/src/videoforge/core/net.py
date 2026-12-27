"""Network helpers with SSRF protection (section F, J).

The platform fetches user-supplied research URLs. Without checks, an attacker
could point the backend at ``http://169.254.169.254/`` or internal services.
:func:`safe_get` resolves the hostname, rejects private/loopback/reserved
addresses, and enforces a response size cap and timeout.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Iterable
from urllib.parse import urlparse

import httpx

from videoforge.core.exceptions import ExternalServiceError, ValidationError

DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_BYTES = 5 * 1024 * 1024  # 5 MB of page text is more than enough

#: Wikimedia and many other hosts reject httpx's default ``python-httpx/x.y.z``
#: User-Agent with 403. Always send a descriptive UA (Wikimedia policy);
#: callers may override via ``headers``.
DEFAULT_USER_AGENT = "VIDEOFORGE-AI/0.1 (local-first autonomous video platform; personal use)"


def _resolve_host(hostname: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ExternalServiceError(
            f"Could not resolve host {hostname!r}", cause=exc, details={"host": hostname}
        ) from exc
    return list({info[4][0] for info in infos})


def _is_public_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_link_local
    )


def assert_public_url(url: str, *, allow_private: bool = False) -> str:
    """Validate *url*; raise :class:`ValidationError` if it is not a public http(s) URL."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValidationError(
            "Only http(s) URLs may be fetched", details={"scheme": parsed.scheme}
        )
    if not parsed.hostname:
        raise ValidationError("URL has no host", details={"url": url})
    if allow_private:
        return url
    for ip_str in _resolve_host(parsed.hostname):
        if not _is_public_ip(ip_str):
            raise ValidationError(
                "Refusing to fetch a private/reserved address",
                details={"host": parsed.hostname, "ip": ip_str},
            )
    return url


def safe_get(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    headers: dict[str, str] | None = None,
    allow_private: bool = False,
    allowed_hosts: Iterable[str] | None = None,
) -> tuple[bytes, httpx.Headers]:
    """Fetch *url* with SSRF protection, a byte cap and a timeout."""
    assert_public_url(url, allow_private=allow_private)
    host = urlparse(url).hostname or ""
    if allowed_hosts is not None:
        allowed = {h.lower() for h in allowed_hosts}
        if host.lower() not in allowed:
            raise ValidationError(
                "Host not in allowlist",
                details={"host": host, "allowed": sorted(allowed)},
            )

    try:
        merged = {"User-Agent": DEFAULT_USER_AGENT}
        if headers:
            merged.update(headers)
        with httpx.Client(follow_redirects=False, timeout=timeout, headers=merged) as client:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ExternalServiceError(
                            f"Response from {host!r} exceeded {max_bytes} bytes",
                            details={"host": host, "max_bytes": max_bytes},
                        )
                    chunks.append(chunk)
        return b"".join(chunks), response.headers
    except httpx.HTTPError as exc:
        raise ExternalServiceError(
            f"Fetch of {host!r} failed: {exc}", cause=exc, details={"url": url}
        ) from exc
