import asyncio
import ipaddress
import socket
import threading
import time
from collections import OrderedDict
from urllib.parse import urlsplit

from app.browser.exceptions import InvalidUrlError, UnsafeDestinationError

ALLOWED_SCHEMES = frozenset({"http", "https"})
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
    }
)
BLOCKED_HOSTNAME_SUFFIXES = (".localhost", ".local", ".internal")

_DNS_CACHE_MAX_SIZE = 512
_DNS_CACHE_TTL_SECONDS = 60.0
_dns_cache: OrderedDict[tuple[str, int], tuple[float, tuple[str, ...]]] = OrderedDict()
_dns_cache_lock = threading.Lock()


def clear_dns_cache() -> None:
    """Clear the bounded in-memory DNS resolution cache (useful for tests)."""
    with _dns_cache_lock:
        _dns_cache.clear()


def _resolve_and_check_host(hostname: str, port: int) -> None:
    """Resolve hostname via DNS (with bounded TTL cache) and reject any restricted IP."""
    cache_key = (hostname, port)
    now = time.monotonic()
    cached_ips: tuple[str, ...] | None = None

    with _dns_cache_lock:
        entry = _dns_cache.get(cache_key)
        if entry is not None:
            expires_at, ips = entry
            if now < expires_at:
                _dns_cache.move_to_end(cache_key)
                cached_ips = ips
            else:
                _dns_cache.pop(cache_key, None)

    if cached_ips is None:
        try:
            addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise UnsafeDestinationError(
                f"Unable to resolve destination host '{hostname}'."
            ) from exc

        if not addr_info:
            raise UnsafeDestinationError(f"No addresses resolved for host '{hostname}'.")

        resolved: list[str] = []
        for entry in addr_info:
            raw_ip = entry[4][0]
            # Strip IPv6 zone identifier if present (e.g., fe80::1%eth0).
            clean_ip = raw_ip.split("%", 1)[0]
            ip_obj = ipaddress.ip_address(clean_ip)
            if _is_disallowed_ip(ip_obj):
                raise UnsafeDestinationError(
                    f"Destination host '{hostname}' resolved to restricted IP '{ip_obj}'."
                )
            if clean_ip not in resolved:
                resolved.append(clean_ip)

        with _dns_cache_lock:
            _dns_cache[cache_key] = (now + _DNS_CACHE_TTL_SECONDS, tuple(resolved))
            _dns_cache.move_to_end(cache_key)
            while len(_dns_cache) > _DNS_CACHE_MAX_SIZE:
                _dns_cache.popitem(last=False)
        return

    for clean_ip in cached_ips:
        ip_obj = ipaddress.ip_address(clean_ip)
        if _is_disallowed_ip(ip_obj):
            raise UnsafeDestinationError(
                f"Destination host '{hostname}' resolved to restricted IP '{ip_obj}'."
            )


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is non-public or unsafe for outbound navigation."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        if _is_disallowed_ip(ip_obj.ipv4_mapped):
            return True

    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_navigation_url(url: str) -> str:
    """Validate that a URL is HTTP/HTTPS and resolves only to public IP addresses.

    Raises InvalidUrlError for malformed or unsupported URLs, and
    UnsafeDestinationError for localhost, loopback, private, link-local, or
    unresolvable destinations.
    """
    candidate = url.strip()
    if not candidate:
        raise InvalidUrlError("URL must not be empty.")

    parsed = urlsplit(candidate)
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise InvalidUrlError(
            f"Unsupported URL scheme '{parsed.scheme or 'none'}'. Only http and https are allowed."
        )

    if parsed.username or parsed.password:
        raise InvalidUrlError("URLs containing embedded credentials are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise InvalidUrlError("URL must include a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_HOSTNAME_SUFFIXES):
        raise UnsafeDestinationError(f"Destination host '{hostname}' is not allowed.")

    port = parsed.port or (443 if scheme == "https" else 80)

    # Check IP literals directly before DNS lookup.
    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_disallowed_ip(ip_literal):
            raise UnsafeDestinationError(
                f"Destination IP '{ip_literal}' is in a restricted network range."
            )
        return candidate

    # Resolve hostname via system DNS (bounded TTL cache) and verify every returned address.
    _resolve_and_check_host(hostname, port)

    return candidate


async def async_validate_navigation_url(url: str) -> str:
    """Validate a navigation URL without blocking the async event loop on DNS."""
    return await asyncio.to_thread(validate_navigation_url, url)
