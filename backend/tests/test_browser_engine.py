from pathlib import Path

from fastapi.testclient import TestClient
from playwright.async_api import Error as PlaywrightError
import pytest

from app.browser import url_policy
from app.browser.exceptions import BrowserUnavailableError
from app.browser.runtime import BrowserRuntime
from app.core.config import settings
from app.main import create_app


def test_health_endpoint_preserved() -> None:
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == settings.app_name


@pytest.mark.asyncio
async def test_runtime_startup_and_shutdown() -> None:
    runtime = BrowserRuntime()
    await runtime.start()
    context, page = await runtime.create_context_and_page(headless=True)
    assert not page.is_closed()
    await runtime.close_page(page)
    assert page.is_closed()
    await runtime.close_context(context)
    await runtime.shutdown()


@pytest.mark.asyncio
async def test_missing_chromium_binary_handled_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = BrowserRuntime()
    await runtime.start()

    async def fake_launch(*args: object, **kwargs: object) -> None:
        raise PlaywrightError("Executable doesn't exist at C:\\missing\\chrome.exe")

    assert runtime._playwright is not None
    monkeypatch.setattr(runtime._playwright.chromium, "launch", fake_launch)

    try:
        with pytest.raises(BrowserUnavailableError, match="playwright install chromium"):
            await runtime.create_context_and_page(headless=True)
    finally:
        await runtime.shutdown()


def test_session_lifecycle_and_invalid_ids() -> None:
    app = create_app()
    with TestClient(app) as client:
        # Unknown session returns 404
        missing = client.get("/api/browser/sessions/nonexistent-id")
        assert missing.status_code == 404

        # Create session
        created = client.post("/api/browser/sessions")
        assert created.status_code == 201
        session_data = created.json()
        session_id = session_data["session_id"]
        assert session_data["status"] == "active"

        # Retrieve session
        fetched = client.get(f"/api/browser/sessions/{session_id}")
        assert fetched.status_code == 200
        assert fetched.json()["session_id"] == session_id

        # Delete session
        deleted = client.delete(f"/api/browser/sessions/{session_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"session_id": session_id, "closed": True}

        # Subsequent retrieval returns 404
        after_delete = client.get(f"/api/browser/sessions/{session_id}")
        assert after_delete.status_code == 404


def test_navigate_observe_screenshot_and_safety(
    local_test_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_validate = url_policy.validate_navigation_url

    async def allow_fixture_only(url: str) -> str:
        if url.startswith(local_test_server):
            return url
        return real_validate(url)

    monkeypatch.setattr(url_policy, "async_validate_navigation_url", allow_fixture_only)

    app = create_app()
    created_screenshots: list[Path] = []
    with TestClient(app) as client:
        session_id = client.post("/api/browser/sessions").json()["session_id"]

        try:
            # 1. Navigate to safe fixture page
            nav = client.post(
                f"/api/browser/sessions/{session_id}/navigate",
                json={"url": f"{local_test_server}/safe", "wait_until": "domcontentloaded"},
            )
            assert nav.status_code == 200
            nav_body = nav.json()
            assert nav_body["final_url"] == f"{local_test_server}/safe"
            assert nav_body["title"] == "BrowseX Test Page"
            assert nav_body["http_status"] == 200

            # 2. Observe page content & verify sensitive values are excluded
            obs = client.get(f"/api/browser/sessions/{session_id}/observe")
            assert obs.status_code == 200
            obs_body = obs.json()
            assert obs_body["url"] == f"{local_test_server}/safe"
            assert obs_body["title"] == "BrowseX Test Page"
            assert obs_body["content_trust"] == "untrusted_web_content"
            assert "BrowseX Fixture Heading" in obs_body["visible_text"]
            assert obs_body["metadata"]["description"] == "Controlled BrowseX test page"
            assert obs_body["metadata"]["language"] == "en"
            assert len(obs_body["interactive_elements"]) >= 3
            serialized = obs.text
            assert "supersecret123" not in serialized
            assert "tok_hidden" not in serialized

            # 3. Capture PNG screenshot
            shot = client.post(f"/api/browser/sessions/{session_id}/screenshot")
            assert shot.status_code == 200
            shot_body = shot.json()
            assert shot_body["content_type"] == "image/png"
            assert shot_body["relative_path"].startswith("screenshots/")
            assert shot_body["size_bytes"] > 0

            disk_path = settings.resolved_screenshot_dir / shot_body["filename"]
            assert disk_path.exists()
            created_screenshots.append(disk_path)

            # 4. Reject unsupported scheme & private/localhost URLs via API
            bad_scheme = client.post(
                f"/api/browser/sessions/{session_id}/navigate",
                json={"url": "file:///C:/Windows/win.ini"},
            )
            assert bad_scheme.status_code == 400

            bad_private = client.post(
                f"/api/browser/sessions/{session_id}/navigate",
                json={"url": "http://169.254.169.254/latest/meta-data/"},
            )
            assert bad_private.status_code == 400

            # 5. Block redirect to private IP
            redirect_blocked = client.post(
                f"/api/browser/sessions/{session_id}/navigate",
                json={"url": f"{local_test_server}/redirect-to-private"},
            )
            assert redirect_blocked.status_code == 400

            # 6. Navigation timeout
            timed_out = client.post(
                f"/api/browser/sessions/{session_id}/navigate",
                json={"url": f"{local_test_server}/slow", "timeout_ms": 1000},
            )
            assert timed_out.status_code == 504
        finally:
            client.delete(f"/api/browser/sessions/{session_id}")
            for file_path in created_screenshots:
                file_path.unlink(missing_ok=True)


def test_session_cleanup_after_page_closed() -> None:
    app = create_app()
    with TestClient(app) as client:
        session_id = client.post("/api/browser/sessions").json()["session_id"]

        # Simulate unexpected page closure / crash
        manager = app.state.browser_session_manager
        session = manager._sessions[session_id]
        client.portal.call(session.page.close)  # type: ignore[attr-defined]

        # Accessing closed session reports 410 Gone instead of crashing
        obs = client.get(f"/api/browser/sessions/{session_id}/observe")
        assert obs.status_code == 410

        # Cleanup still succeeds
        deleted = client.delete(f"/api/browser/sessions/{session_id}")
        assert deleted.status_code == 200
        assert deleted.json()["closed"] is True
