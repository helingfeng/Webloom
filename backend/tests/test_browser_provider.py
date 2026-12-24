"""Playwright 启动配置、子进程配置隔离和资源清理。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app.engine.browser import (
    BrowserOptions,
    launch_browser,
    managed_browser,
)


@pytest.mark.parametrize(
    ("window_mode", "expected_headless"),
    [("default", False), ("headed", False), ("headless", True)],
)
async def test_playwright_uses_client_proxy_and_window_mode(monkeypatch, window_mode, expected_headless):
    import playwright.async_api

    browser = SimpleNamespace(close=AsyncMock())
    launch = AsyncMock(return_value=browser)
    owner = SimpleNamespace(chromium=SimpleNamespace(launch=launch), stop=AsyncMock())
    monkeypatch.setattr(
        playwright.async_api,
        "async_playwright",
        lambda: SimpleNamespace(start=AsyncMock(return_value=owner)),
    )
    options = BrowserOptions(
        proxy_url="http://user:pass@proxy.test:8080",
        window_mode=window_mode,
    )
    async with managed_browser(options, headless=False) as actual:
        assert actual is browser
    launch.assert_awaited_once_with(
        headless=expected_headless,
        proxy={"server": "http://proxy.test:8080", "username": "user", "password": "pass"},
    )
    browser.close.assert_awaited_once()
    owner.stop.assert_awaited_once()


async def test_playwright_cleanup_on_launch_failure(monkeypatch):
    import playwright.async_api

    owner = SimpleNamespace(
        chromium=SimpleNamespace(
            launch=AsyncMock(side_effect=RuntimeError("launch failed"))
        ),
        stop=AsyncMock(),
    )
    monkeypatch.setattr(
        playwright.async_api,
        "async_playwright",
        lambda: SimpleNamespace(start=AsyncMock(return_value=owner)),
    )
    with pytest.raises(RuntimeError, match="launch failed"):
        await launch_browser(BrowserOptions())
    owner.stop.assert_awaited_once()


def test_child_configuration_roundtrip_and_secret_free_status(monkeypatch):
    options = BrowserOptions(
        window_mode="headed",
        proxy_url="http://user:pass@proxy.test",
    )
    for key, value in options.to_subprocess_env().items():
        monkeypatch.setenv(key, value)
    assert BrowserOptions.from_subprocess_env() == options
    assert "user:pass" not in repr(options)
    assert set(options.to_subprocess_env()) == {"ATP_BROWSER_OPTIONS"}
    status = options.public_status()
    assert status["ready"] and status["engine"] == "playwright"
    assert "proxy.test" not in str(status)


def test_old_browser_env_configuration_is_ignored(tmp_path):
    from app.config import Settings

    env_path = tmp_path / ".env"
    env_path.write_text(
        "BROWSER_ENGINE=cloakbrowser\nCLOAKBROWSER_LICENSE_KEY=legacy-test-value\n"
        "CLOAKBROWSER_PROXY_URL=http://legacy.test:8080\nPLAYWRIGHT_TIMEOUT=1234\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_path)
    assert settings.playwright_timeout == 1234
    assert "legacy-test-value" not in repr(settings)


async def test_context_exception_still_closes_stock_browser(monkeypatch):
    import playwright.async_api

    browser = SimpleNamespace(close=AsyncMock())
    owner = SimpleNamespace(
        chromium=SimpleNamespace(launch=AsyncMock(return_value=browser)),
        stop=AsyncMock(),
    )
    monkeypatch.setattr(
        playwright.async_api,
        "async_playwright",
        lambda: SimpleNamespace(start=AsyncMock(return_value=owner)),
    )
    with pytest.raises(ValueError):
        async with managed_browser(BrowserOptions(window_mode="headed")):
            raise ValueError("script failed")
    assert owner.chromium.launch.call_args.kwargs["headless"] is False
    browser.close.assert_awaited_once()
    owner.stop.assert_awaited_once()


async def test_recorder_uses_shared_engine_and_current_protocol(monkeypatch, tmp_path):
    from contextlib import asynccontextmanager
    from app.engine import browser as provider
    from app.services.recording_service import RecordingSession, _run_recorder

    channel = SimpleNamespace(send=AsyncMock())
    page = SimpleNamespace(goto=AsyncMock())
    context = SimpleNamespace(
        _impl_obj=SimpleNamespace(_channel=channel),
        new_page=AsyncMock(return_value=page),
        add_init_script=AsyncMock(),
        pages=[],
        on=lambda *args: None,
        set_default_timeout=lambda value: None,
    )
    browser = SimpleNamespace(new_context=AsyncMock(return_value=context))
    seen = {}

    @asynccontextmanager
    async def managed(options, *, headless):
        seen["headless"] = headless
        try:
            yield browser
        finally:
            seen["closed"] = True

    monkeypatch.setattr(provider, "managed_browser", managed)
    monkeypatch.setattr(
        "app.services.recording_service.get_browser_options",
        AsyncMock(return_value=BrowserOptions()),
    )
    session = RecordingSession(1, "https://example.test", tmp_path / "record.py")
    await _run_recorder(session, {}, {"token": "test"}, [])
    assert seen == {
        "headless": False,
        "closed": True,
    }
    assert channel.send.call_args.args[0:2] == ("showRecorder", None)
    assert channel.send.call_args.args[2]["language"] == "python-async"
    context.add_init_script.assert_awaited_once()
    page.goto.assert_awaited_once()
