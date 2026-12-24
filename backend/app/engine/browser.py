"""统一浏览器适配；子进程仅接收显式浏览器配置，不读取后端 .env。"""

from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
import asyncio
import json
import os
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import unquote, urlsplit


BrowserWindowMode = Literal["default", "headed", "headless"]
BROWSER_ENGINE = "playwright"


class BrowserLaunchError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def default_chromium_user_agent() -> str | None:
    """读取本机 Chromium 默认 UA；失败时回退浏览器默认值。"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context()
                page = context.new_page()
                user_agent = page.evaluate("navigator.userAgent")
                context.close()
                return user_agent
            finally:
                browser.close()
    except Exception:
        return None


def playwright_proxy_config(proxy_url: str | None) -> dict[str, str] | None:
    """把代理 URL 转为 Playwright launch 的 proxy 参数（含 user/pass 认证）。"""
    if not proxy_url:
        return None
    try:
        parsed = urlsplit(proxy_url)
    except ValueError:
        raise BrowserLaunchError("代理地址格式不合法") from None
    if parsed.scheme not in ("http", "https", "socks5") or not parsed.hostname:
        raise BrowserLaunchError("代理地址格式不合法")
    config = {"server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port or 80}"}
    if parsed.username:
        config["username"] = unquote(parsed.username)
        if parsed.password:
            config["password"] = unquote(parsed.password)
    return config


def _platform_from_user_agent(user_agent: str) -> str | None:
    if "Windows" in user_agent:
        return "Win32"
    if "iPhone" in user_agent:
        return "iPhone"
    if "Macintosh" in user_agent or "Mac OS X" in user_agent:
        return "MacIntel"
    if "Linux" in user_agent or "Android" in user_agent:
        return "Linux x86_64"
    return None


@dataclass(frozen=True)
class BrowserOptions:
    proxy_url: str | None = field(default=None, repr=False)
    window_mode: BrowserWindowMode = "default"
    user_agent: str | None = None
    accept_language: str | None = None
    locale: str | None = None
    timezone: str | None = None
    viewport_width: int | None = None
    viewport_height: int | None = None
    screen_width: int | None = None
    screen_height: int | None = None
    device_scale_factor: float | None = None
    is_mobile: bool | None = None
    has_touch: bool | None = None
    navigator_platform: str | None = None
    hardware_concurrency: int | None = None
    device_memory: float | None = None
    color_scheme: str | None = None
    extra_http_headers: dict[str, str] = field(default_factory=dict)

    async def resolve_identity(self) -> "BrowserOptions":
        """补全与 UA 匹配的客户端信息；仅对未显式填写的字段生效。"""
        options = self
        if options.user_agent:
            mobile = "Mobile" in options.user_agent and "iPhone" in options.user_agent
            platform = options.navigator_platform or _platform_from_user_agent(
                options.user_agent
            )
            options = replace(
                options,
                is_mobile=options.is_mobile if options.is_mobile is not None else mobile,
                has_touch=options.has_touch if options.has_touch is not None else mobile,
                navigator_platform=platform,
            )
        if options.user_agent:
            return options
        if not (
            options.proxy_url
            or options.accept_language
            or options.locale
            or options.viewport_width
            or options.navigator_platform
        ):
            return options
        user_agent = await asyncio.to_thread(default_chromium_user_agent)
        if not user_agent:
            return options
        user_agent = user_agent.replace("HeadlessChrome", "Chrome")
        mobile = "Mobile" in user_agent and "iPhone" in user_agent
        platform = options.navigator_platform or _platform_from_user_agent(user_agent)
        return replace(
            options,
            user_agent=user_agent,
            is_mobile=options.is_mobile if options.is_mobile is not None else mobile,
            has_touch=options.has_touch if options.has_touch is not None else mobile,
            navigator_platform=platform,
        )

    def to_subprocess_env(self) -> dict[str, str]:
        return {
            "ATP_BROWSER_OPTIONS": json.dumps(
                {
                    "proxy_url": self.proxy_url,
                    "window_mode": self.window_mode,
                    "user_agent": self.user_agent,
                    "accept_language": self.accept_language,
                    "locale": self.locale,
                    "timezone": self.timezone,
                    "viewport_width": self.viewport_width,
                    "viewport_height": self.viewport_height,
                    "screen_width": self.screen_width,
                    "screen_height": self.screen_height,
                    "device_scale_factor": self.device_scale_factor,
                    "is_mobile": self.is_mobile,
                    "has_touch": self.has_touch,
                    "navigator_platform": self.navigator_platform,
                    "hardware_concurrency": self.hardware_concurrency,
                    "device_memory": self.device_memory,
                    "color_scheme": self.color_scheme,
                    "extra_http_headers": self.extra_http_headers,
                }
            ),
        }

    @classmethod
    def from_subprocess_env(cls) -> "BrowserOptions":
        data = json.loads(os.environ.get("ATP_BROWSER_OPTIONS", "{}"))
        return cls(**data)

    @property
    def identity_configured(self) -> bool:
        return any(
            (
                self.user_agent,
                self.accept_language,
                self.locale,
                self.timezone,
                self.viewport_width,
                self.navigator_platform,
                self.hardware_concurrency,
                self.device_memory,
                self.extra_http_headers,
            )
        )

    def context_options(self, extra_http_headers: dict[str, str] | None = None) -> dict:
        """把已验证的浏览器身份转为 Playwright ``new_context`` 参数。"""
        options: dict[str, Any] = {}
        if self.user_agent:
            options["user_agent"] = self.user_agent
        if self.locale:
            options["locale"] = self.locale
        if self.timezone:
            options["timezone_id"] = self.timezone
        if self.viewport_width and self.viewport_height:
            options["viewport"] = {
                "width": self.viewport_width,
                "height": self.viewport_height,
            }
        if self.screen_width and self.screen_height:
            options["screen"] = {
                "width": self.screen_width,
                "height": self.screen_height,
            }
        if self.device_scale_factor and self.device_scale_factor > 0:
            options["device_scale_factor"] = self.device_scale_factor
        if self.is_mobile is not None:
            options["is_mobile"] = self.is_mobile
        if self.has_touch is not None:
            options["has_touch"] = self.has_touch
        if self.color_scheme:
            options["color_scheme"] = self.color_scheme
        headers = dict(extra_http_headers or {})
        existing_names = {name.lower(): name for name in headers}
        for name, value in self.extra_http_headers.items():
            if name.lower() not in existing_names:
                headers[name] = value
                existing_names[name.lower()] = name
        if self.accept_language:
            header_names = {name.lower() for name in headers}
            if "accept-language" not in header_names:
                headers["Accept-Language"] = self.accept_language
        if headers:
            options["extra_http_headers"] = headers
        return options

    def identity_init_script(self) -> str | None:
        """仅覆盖显式配置的 navigator 属性，避免覆盖站点自己的初始化脚本。"""
        overrides: dict[str, Any] = {}
        if self.navigator_platform:
            overrides["platform"] = self.navigator_platform
        if self.hardware_concurrency:
            overrides["hardwareConcurrency"] = self.hardware_concurrency
        if self.device_memory:
            overrides["deviceMemory"] = self.device_memory
        if self.identity_configured or self.proxy_url:
            overrides["webdriver"] = False
        if self.locale:
            languages = [
                part.split(";", 1)[0].strip()
                for part in (self.accept_language or self.locale).split(",")
            ]
            languages = [language for language in languages if language]
            if languages:
                overrides["language"] = languages[0]
                overrides["languages"] = languages
        if not overrides:
            return None
        values = json.dumps(overrides, ensure_ascii=False)
        return (
            "(() => { const values = " + values + "; "
            "for (const [key, value] of Object.entries(values)) { "
            "try { "
            "const descriptor = Object.getOwnPropertyDescriptor(Navigator.prototype, key); "
            "Object.defineProperty(Navigator.prototype, key, { "
            "get: () => value, configurable: true, enumerable: descriptor?.enumerable ?? false }); "
            "} catch (_) {} } })();"
        )

    def public_status(self) -> dict:
        return {
            "engine": BROWSER_ENGINE,
            "ready": True,
            "proxy_configured": bool(self.proxy_url),
            "identity_configured": self.identity_configured,
            "message": "使用 Playwright Chromium",
        }


@dataclass
class BrowserResource:
    browser: Any
    playwright: Any
    _closed: bool = False

    async def stop(self) -> None:
        if self.playwright is not None:
            owner, self.playwright = self.playwright, None
            await owner.stop()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self.browser.close()
        finally:
            await self.stop()


async def launch_browser(
    options: BrowserOptions, *, headless: bool = True
) -> BrowserResource:
    from playwright.async_api import async_playwright

    if options.window_mode != "default":
        headless = options.window_mode == "headless"
    launch_kwargs: dict[str, Any] = {"headless": headless}
    if options.proxy_url:
        launch_kwargs["proxy"] = playwright_proxy_config(options.proxy_url)
    playwright = await async_playwright().start()
    try:
        browser = await playwright.chromium.launch(**launch_kwargs)
    except BaseException:
        await playwright.stop()
        raise
    return BrowserResource(browser, playwright)


async def create_browser_context(
    browser: Any,
    options: BrowserOptions,
    *,
    extra_http_headers: dict[str, str] | None = None,
    context_options: dict[str, Any] | None = None,
) -> Any:
    """所有浏览器场景共用的 context 创建入口，保证代理身份一致。"""
    kwargs = options.context_options(extra_http_headers)
    if context_options:
        kwargs.update(context_options)
    context = await browser.new_context(**kwargs)
    script = options.identity_init_script()
    if script:
        await context.add_init_script(script)
    return context


@asynccontextmanager
async def managed_browser(options: BrowserOptions, *, headless: bool = True):
    resource = await launch_browser(options, headless=headless)
    try:
        yield resource.browser
    finally:
        await resource.close()
