from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
from typing import Iterator

import pytest


class _FixtureHandler(BaseHTTPRequestHandler):
    """Controlled local HTTP fixture server for deterministic browser tests."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/safe":
            body = (
                "<!doctype html>"
                "<html lang='en'>"
                "<head>"
                "<meta name='description' content='Controlled BrowseX test page' />"
                "<link rel='canonical' href='https://example.test/safe' />"
                "<title>BrowseX Test Page</title>"
                "</head>"
                "<body>"
                "<h1>BrowseX Fixture Heading</h1>"
                "<p>This is visible fixture content for automated testing.</p>"
                "<a href='/other'>More Info</a>"
                "<button type='button'>Run Action</button>"
                "<label for='user-email'>Email</label>"
                "<input id='user-email' type='email' placeholder='name@example.com' />"
                "<input id='secret-pass' type='password' value='supersecret123' />"
                "<input type='hidden' name='csrf' value='tok_hidden' />"
                "</body>"
                "</html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/slow":
            time.sleep(2.5)
            body = b"<html><title>Slow</title><body>Done</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/redirect-to-private":
            self.send_response(302)
            self.send_header("Location", "http://10.0.0.1/internal")
            self.end_headers()
            return

        self.send_response(404)
        self.end_headers()


@pytest.fixture(scope="session")
def local_test_server() -> Iterator[str]:
    """Start a local HTTP server on an ephemeral port for offline tests."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
