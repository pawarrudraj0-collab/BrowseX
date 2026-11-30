import asyncio
import ipaddress
import socket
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

    # Resolve hostname via system DNS and verify every returned address.
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeDestinationError(
            f"Unable to resolve destination host '{hostname}'."
        ) from exc

    if not addr_info:
        raise UnsafeDestinationError(f"No addresses resolved for host '{hostname}'.")

    for entry in addr_info:
        raw_ip = entry[4][0]
        # Strip IPv6 zone identifier if present (e.g., fe80::1%eth0).
        clean_ip = raw_ip.split("%", 1)[0]
        ip_obj = ipaddress.ip_address(clean_ip)
        if _is_disallowed_ip(ip_obj):
            raise UnsafeDestinationError(
                f"Destination host '{hostname}' resolved to restricted IP '{ip_obj}'."
            )

    return candidate


async def async_validate_navigation_url(url: str) -> str:
    """Validate a navigation URL without blocking the async event loop on DNS."""
    return await asyncio.to_thread(validate_navigation_url, url)
