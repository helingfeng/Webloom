"""每次启动浏览器时读取所选客户端配置。"""

from app.database import AsyncSessionLocal
from app.engine.browser import BrowserOptions
from app.services.browser_proxy_service import pick_proxy_profile


async def get_browser_options() -> BrowserOptions:
    async with AsyncSessionLocal() as db:
        profile = await pick_proxy_profile(db)
    if profile is None:
        return BrowserOptions()
    return BrowserOptions(
        proxy_url=profile.proxy_url,
        window_mode=profile.window_mode,
        user_agent=profile.user_agent,
        accept_language=profile.accept_language,
        locale=profile.locale,
        timezone=profile.timezone,
        viewport_width=profile.viewport_width,
        viewport_height=profile.viewport_height,
        screen_width=profile.screen_width,
        screen_height=profile.screen_height,
        device_scale_factor=profile.device_scale_factor,
        is_mobile=profile.is_mobile,
        has_touch=profile.has_touch,
        navigator_platform=profile.navigator_platform,
        hardware_concurrency=profile.hardware_concurrency,
        device_memory=profile.device_memory,
        color_scheme=profile.color_scheme,
        extra_http_headers=profile.extra_http_headers,
    )
