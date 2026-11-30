import socket

import pytest

from app.browser.exceptions import InvalidUrlError, UnsafeDestinationError
from app.browser.url_policy import validate_navigation_url


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "file:///etc/passwd",
        "file:///C:/Windows/win.ini",
        "javascript:alert(1)",
        "data:text/html,<h1>hi</h1>",
        "ftp://example.com/file",
        "http://user:pass@example.com/",
        "https:///missing-host",
    ],
)
def test_rejects_unsupported_or_malformed_urls(bad_url: str) -> None:
    with pytest.raises(InvalidUrlError):
        validate_navigation_url(bad_url)


@pytest.mark.parametrize(
    "private_url",
    [
        "http://localhost:8000",
        "https://sub.localhost/test",
        "http://127.0.0.1:8080",
        "http://[::1]:8000",
        "http://0.0.0.0/",
        "http://10.0.0.1/",
        "http://172.16.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://service.internal/admin",
    ],
)
def test_rejects_localhost_and_private_addresses(private_url: str) -> None:
    with pytest.raises(UnsafeDestinationError):
        validate_navigation_url(private_url)


def test_rejects_hostname_resolving_to_private_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(host: str, port: int, type: int = 0) -> list[tuple[object, ...]]:  # noqa: A002
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeDestinationError):
        validate_navigation_url("https://rebind-test.example.com/page")


def test_allows_public_ip_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(host: str, port: int, type: int = 0) -> list[tuple[object, ...]]:  # noqa: A002
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert validate_navigation_url("https://example.com/research") == "https://example.com/research"
