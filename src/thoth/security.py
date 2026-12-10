"""Security primitives: SSRF-safe fetching and request guards.

SSRF policy: user-influenced URLs (web-search results, download-connector
targets from specs) must resolve to public IPs only. Private/loopback/
link-local/reserved addresses are rejected before connecting, and every
redirect hop is re-validated. DNS is resolved by the injectable
`resolver` (tests pin it; production uses socket.getaddrinfo).
Residual risk (documented): a TOCTOU DNS-rebinding gap remains between
validation and connect in the default urllib path.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import urllib.error
import urllib.parse
import urllib.request


class SSRFBlocked(ValueError):
    pass


def _default_resolver(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def validate_public_url(url: str, resolver=None) -> list[str]:
    """Raise SSRFBlocked unless url is http(s) and every resolved IP is public.
    THOTH_ALLOW_PRIVATE_FETCH=1 bypasses (local dev only)."""
    if os.environ.get("THOTH_ALLOW_PRIVATE_FETCH", "").lower() in ("1", "true"):
        return []
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SSRFBlocked(f"unsupported or hostless URL: {url[:120]}")
    resolver = resolver or _default_resolver
    try:
        ips = resolver(parsed.hostname)
    except Exception as e:
        raise SSRFBlocked(f"DNS resolution failed for {parsed.hostname}: {e}") from e
    if not ips:
        raise SSRFBlocked(f"no addresses for {parsed.hostname}")
    for ip in ips:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            raise SSRFBlocked(f"unparsable address {ip!r} for {parsed.hostname}")
        if not addr.is_global:
            raise SSRFBlocked(f"non-public address {ip} for {parsed.hostname} blocked (SSRF guard)")
    return ips


class _GuidedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def guarded_urlopen(url: str, timeout: float = 20.0, headers: dict | None = None,
                    data: bytes | None = None, method: str | None = None,
                    max_bytes: int = 2_000_000, resolver=None) -> bytes:
    """Validate URL (and redirect hops), fetch with caps. Returns body bytes."""
    validate_public_url(url, resolver=resolver)
    opener = urllib.request.build_opener(_GuidedRedirectHandler())
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with opener.open(req, timeout=timeout) as r:
        return r.read(max_bytes + 1)[:max_bytes]
