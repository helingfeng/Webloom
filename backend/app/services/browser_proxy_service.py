"""浏览器代理池：CRUD、使用策略（随机 / 轮询）与浏览器身份选择。

- 代理密码明文存平台库（本地单用户场景），列表/详情接口不回传，仅 has_password。
- 执行脚本和浏览器模拟每次启动浏览器前取一个代理及其 UA/locale/视口等身份快照。
"""

import random
import re
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.browser import BrowserWindowMode
from app.models.browser_proxy import BrowserProxy, BrowserProxySetting
from app.schemas.browser_proxy import (
    BrowserProxyCreate,
    BrowserProxyUpdate,
    ProxyStrategy,
)

DEFAULT_STRATEGY: ProxyStrategy = "round_robin"
_PROTOCOLS = ("http", "https", "socks5")


@dataclass(frozen=True)
class ProxySetting:
    enabled: bool
    strategy: ProxyStrategy


@dataclass(frozen=True)
class ProxyProfile:
    """一次浏览器启动使用的代理与客户端身份快照。"""

    proxy_url: str | None = field(repr=False)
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
    is_mobile: bool = False
    has_touch: bool = False
    navigator_platform: str | None = None
    hardware_concurrency: int | None = None
    device_memory: float | None = None
    color_scheme: str | None = None
    extra_http_headers: dict[str, str] = field(default_factory=dict)


def proxy_to_url(proxy: BrowserProxy) -> str:
    """还原为代理 URL（含认证信息）。"""
    auth = ""
    if proxy.username:
        auth = quote(proxy.username, safe="")
        if proxy.password:
            auth += ":" + quote(proxy.password, safe="")
        auth += "@"
    return f"{proxy.protocol}://{auth}{proxy.host}:{proxy.port}"


def proxy_profile(proxy: BrowserProxy) -> ProxyProfile:
    """把 ORM 条目转为不可变的浏览器启动快照。"""
    return ProxyProfile(
        proxy_url=proxy_to_url(proxy) if proxy.proxy_enabled else None,
        window_mode=proxy.window_mode,
        user_agent=proxy.user_agent.strip() or None,
        accept_language=proxy.accept_language.strip() or None,
        locale=proxy.locale.strip() or None,
        timezone=proxy.timezone.strip() or None,
        viewport_width=proxy.viewport_width or None,
        viewport_height=proxy.viewport_height or None,
        screen_width=proxy.screen_width or None,
        screen_height=proxy.screen_height or None,
        device_scale_factor=proxy.device_scale_factor or None,
        is_mobile=bool(proxy.is_mobile),
        has_touch=bool(proxy.has_touch),
        navigator_platform=proxy.navigator_platform.strip() or None,
        hardware_concurrency=proxy.hardware_concurrency or None,
        device_memory=proxy.device_memory or None,
        color_scheme=proxy.color_scheme or None,
        extra_http_headers=dict(getattr(proxy, "extra_http_headers", None) or {}),
    )


def _validate_host(host: str, *, required: bool) -> str:
    host = host.strip()
    if required and not host:
        raise ValueError("代理主机不能为空")
    if "://" in host or "/" in host or " " in host or "@" in host:
        raise ValueError("代理主机只填写主机名或 IP，不要包含协议、路径或账号")
    return host


def _validate_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 255:
        raise ValueError("代理名称不能为空且最长 255 字符")
    return name


def _validate_identity(payload: BrowserProxyCreate | BrowserProxyUpdate) -> None:
    """校验客户端字段格式；尺寸组合在合并旧值后校验。"""
    data = payload.model_dump(exclude_unset=True)
    for name in ("user_agent", "accept_language", "navigator_platform"):
        value = data.get(name)
        if isinstance(value, str) and ("\r" in value or "\n" in value):
            raise ValueError(f"{name} 不能包含换行")
    _validate_timezone(data.get("timezone"))
    extra_headers = data.get("extra_http_headers")
    if isinstance(extra_headers, dict):
        for name, value in extra_headers.items():
            if not name.strip() or any(char.isspace() for char in name):
                raise ValueError("附加请求头名称不能为空或包含空白")
            if "\r" in value or "\n" in value:
                raise ValueError(f"附加请求头 {name} 不能包含换行")


def _validate_dimensions(
    viewport_width: int,
    viewport_height: int,
    screen_width: int,
    screen_height: int,
) -> None:
    if viewport_width <= 0 or viewport_height <= 0:
        raise ValueError("视口宽度和高度必须大于 0")
    if screen_width <= 0 or screen_height <= 0:
        raise ValueError("屏幕宽度和高度必须大于 0")
    if screen_width and viewport_width and screen_width < viewport_width:
        raise ValueError("屏幕宽度不能小于视口宽度")
    if screen_height and viewport_height and screen_height < viewport_height:
        raise ValueError("屏幕高度不能小于视口高度")


def _validate_timezone(value: str | None) -> None:
    if isinstance(value, str) and value.strip():
        try:
            ZoneInfo(value.strip())
        except ZoneInfoNotFoundError as exc:
            raise ValueError("时区必须是合法的 IANA 时区，例如 Asia/Shanghai") from exc


def _clean_identity(data: dict) -> dict:
    for key in (
        "user_agent",
        "accept_language",
        "locale",
        "timezone",
        "navigator_platform",
    ):
        if key in data and isinstance(data[key], str):
            data[key] = data[key].strip()
    return data


async def list_proxies(db: AsyncSession) -> list[BrowserProxy]:
    return list(
        (await db.execute(select(BrowserProxy).order_by(BrowserProxy.id))).scalars()
    )


async def get_proxy(db: AsyncSession, proxy_id: int) -> BrowserProxy | None:
    return await db.get(BrowserProxy, proxy_id)


async def create_proxy(db: AsyncSession, payload: BrowserProxyCreate) -> BrowserProxy:
    _validate_identity(payload)
    data = _clean_identity(payload.model_dump(exclude={"password"}))
    data["extra_http_headers"] = dict(data.get("extra_http_headers") or {})
    _validate_dimensions(
        data["viewport_width"],
        data["viewport_height"],
        data["screen_width"],
        data["screen_height"],
    )
    proxy = BrowserProxy(
        **{
            **data,
            "name": _validate_name(payload.name),
            "host": _validate_host(payload.host, required=payload.proxy_enabled),
            "username": payload.username.strip(),
        },
        password=payload.password,
    )
    db.add(proxy)
    await db.commit()
    await db.refresh(proxy)
    return proxy


async def update_proxy(
    db: AsyncSession, proxy: BrowserProxy, payload: BrowserProxyUpdate
) -> BrowserProxy:
    _validate_identity(payload)
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    data = _clean_identity(data)
    if "name" in data:
        data["name"] = _validate_name(data["name"])
    host = _validate_host(
        data.get("host", proxy.host),
        required=data.get("proxy_enabled", proxy.proxy_enabled),
    )
    if "host" in data:
        data["host"] = host
    if "username" in data:
        data["username"] = data["username"].strip()
    if "extra_http_headers" in data:
        data["extra_http_headers"] = dict(data["extra_http_headers"] or {})
    _validate_timezone(data.get("timezone", proxy.timezone))
    merged = {
        key: getattr(proxy, key)
        for key in (
            "viewport_width",
            "viewport_height",
            "screen_width",
            "screen_height",
        )
    }
    merged.update({key: value for key, value in data.items() if key in merged})
    _validate_dimensions(
        merged["viewport_width"],
        merged["viewport_height"],
        merged["screen_width"],
        merged["screen_height"],
    )
    for key, value in data.items():
        setattr(proxy, key, value)
    await db.commit()
    await db.refresh(proxy)
    return proxy


async def delete_proxy(db: AsyncSession, proxy: BrowserProxy) -> None:
    await db.delete(proxy)
    await db.commit()


async def _get_setting_row(db: AsyncSession) -> BrowserProxySetting:
    row = await db.get(BrowserProxySetting, 1)
    if row is None:
        row = BrowserProxySetting(id=1, enabled=True, strategy=DEFAULT_STRATEGY, cursor=0)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


async def get_setting(db: AsyncSession) -> ProxySetting:
    row = await db.get(BrowserProxySetting, 1)
    if row is None:
        return ProxySetting(enabled=True, strategy=DEFAULT_STRATEGY)
    strategy: ProxyStrategy = "random" if row.strategy == "random" else "round_robin"
    return ProxySetting(enabled=bool(row.enabled), strategy=strategy)


async def update_setting(
    db: AsyncSession,
    enabled: bool | None = None,
    strategy: ProxyStrategy | None = None,
) -> ProxySetting:
    row = await _get_setting_row(db)
    if enabled is not None:
        row.enabled = enabled
    if strategy is not None:
        if strategy not in ("random", "round_robin"):
            raise ValueError("代理选择策略仅支持 random 或 round_robin")
        row.strategy = strategy
    await db.commit()
    return ProxySetting(enabled=bool(row.enabled), strategy=row.strategy)  # type: ignore[arg-type]


async def _enabled_proxies(db: AsyncSession) -> list[BrowserProxy]:
    return list(
        (
            await db.execute(
                select(BrowserProxy)
                .where(BrowserProxy.enabled.is_(True))
                .order_by(BrowserProxy.id)
            )
        ).scalars()
    )


async def pick_proxy_url(db: AsyncSession) -> str | None:
    """返回所选客户端的代理 URL，直连时返回 None。"""
    profile = await pick_proxy_profile(db)
    return profile.proxy_url if profile else None


async def pick_proxy_profile(db: AsyncSession) -> ProxyProfile | None:
    """按全局策略选择启用的客户端，包含直连配置。"""
    setting = await get_setting(db)
    if not setting.enabled:
        return None
    proxies = await _enabled_proxies(db)
    if not proxies:
        return None
    if setting.strategy == "random":
        return proxy_profile(random.choice(proxies))
    # 轮询：cursor 记录下一次起始位置，持久化在设置行
    row = await _get_setting_row(db)
    index = row.cursor % len(proxies)
    chosen = proxies[index]
    row.cursor = (index + 1) % len(proxies)
    await db.commit()
    return proxy_profile(chosen)


async def setting_summary(db: AsyncSession) -> dict:
    setting = await get_setting(db)
    proxies = await list_proxies(db)
    return {
        "enabled": setting.enabled,
        "strategy": setting.strategy,
        "proxy_count": len(proxies),
        "enabled_count": sum(1 for p in proxies if p.enabled),
    }


def mask_proxy_url(url: str | None) -> str | None:
    """日志/状态展示用：隐藏代理认证密码。"""
    if not url:
        return None
    return re.sub(r"//([^:/@]+):[^@]*@", r"//\1:******@", url)
