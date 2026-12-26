"""Guard for user-configurable provider base URLs.

``https`` is allowed to any host that is not link-local/metadata. Plain ``http``
is allowed only to loopback or hosts listed in ``PROVIDER_ALLOWED_HOSTS``.
Names are resolved at validation time only, so DNS rebinding is not prevented.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from typing import Iterable, Mapping, Optional
from urllib.parse import urlsplit

import httpx

from .errors import ProviderError

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
BLOCKED_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "169.254.0.0/16", "fe80::/10", "fd00::/8", "0.0.0.0/8", "::/128",
    "224.0.0.0/4", "ff00::/8", "100.100.100.200/32",
))
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
BLOCKED_HOSTS = frozenset({"metadata.google.internal", "metadata.goog", "metadata"})


class UnsafeURL(ProviderError):
    pass


def allowed_hosts_from_env(env: Optional[Mapping[str, str]] = None) -> frozenset:
    env = os.environ if env is None else env
    return frozenset(
        h.strip().lower().strip("[]").rstrip(".")
        for h in env.get("PROVIDER_ALLOWED_HOSTS", "").split(",") if h.strip()
    )


def _as_ip(host: str):
    """IP object for literals, including numeric IPv4 forms such as ``2852039166``."""

    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        if not host or not all(c in "0123456789abcdefx." for c in host):
            return None
        try:
            ip = ipaddress.ip_address(socket.inet_aton(host))
        except OSError:
            return None
    if ip.version == 6:
        if ip in _NAT64:
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        ip = ip.ipv4_mapped or ip.sixtofour or ip
    return ip


def _blocked(ip) -> bool:
    return any(ip.version == net.version and ip in net for net in BLOCKED_NETWORKS)


def _resolve(host: str) -> list[str]:
    try:
        return [info[4][0] for info in socket.getaddrinfo(host, None)]
    except (OSError, UnicodeError):
        return []  # unresolvable: the request itself will fail


def validate_base_url(url: str, allowed_hosts: Optional[Iterable[str]] = None) -> str:
    """Return the URL without trailing slash, or raise ``UnsafeURL``."""

    allowed = allowed_hosts_from_env() if allowed_hosts is None else frozenset(allowed_hosts)
    url = (url or "").strip()
    if any(c in url for c in "\\ \t\r\n"):
        raise UnsafeURL("base URL contains whitespace or backslashes")
    try:
        parts = urlsplit(url)
        parts.port  # raises on an invalid port
        parsed_by_client = httpx.URL(url).host
    except (ValueError, httpx.InvalidURL):
        raise UnsafeURL("base URL is not a valid URL") from None
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL("base URL must use http or https")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURL("base URL must not contain credentials")
    if parts.query or parts.fragment:
        raise UnsafeURL("base URL must not contain a query or fragment")
    host = (parts.hostname or "").rstrip(".")
    if not host or not host.isascii() or "%" in parts.netloc:
        raise UnsafeURL("base URL needs a plain ASCII host name")
    if parsed_by_client.lower().rstrip(".") != host:
        raise UnsafeURL("base URL host is ambiguous")
    if host in BLOCKED_HOSTS:
        raise UnsafeURL("base URL points at a metadata service")
    literal = _as_ip(host)
    addresses = [literal] if literal is not None else [_as_ip(a) for a in _resolve(host)]
    if any(ip is not None and _blocked(ip) for ip in addresses):
        raise UnsafeURL("base URL points at a link-local or metadata address")
    if parts.scheme == "http" and host not in LOOPBACK_HOSTS | allowed:
        raise UnsafeURL("plain http is only allowed for localhost or PROVIDER_ALLOWED_HOSTS")
    return url.rstrip("/")
