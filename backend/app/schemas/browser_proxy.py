from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.engine.browser import BrowserWindowMode


ProxyProtocol = Literal["http", "https", "socks5"]
ProxyStrategy = Literal["random", "round_robin"]
ColorScheme = Literal["light", "dark", "no-preference"]


def _validate_headers(headers: dict[str, str]) -> dict[str, str]:
    if len(headers) > 20:
        raise ValueError("附加请求头最多 20 个")
    for name, value in headers.items():
        if not name.strip() or any(char.isspace() for char in name):
            raise ValueError("附加请求头名称不能为空或包含空白")
        if "\r" in value or "\n" in value:
            raise ValueError(f"请求头 {name} 不能包含换行")
        if len(name) > 128 or len(value) > 4096:
            raise ValueError("附加请求头名称或值过长")
    return headers


class BrowserIdentityFields(BaseModel):
    user_agent: str = Field(default="", max_length=1024)
    accept_language: str = Field(default="zh-CN,zh;q=0.9", max_length=255)
    locale: str = Field(default="zh-CN", max_length=32)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    viewport_width: int = Field(default=1440, ge=0, le=16384)
    viewport_height: int = Field(default=900, ge=0, le=16384)
    screen_width: int = Field(default=1440, ge=0, le=16384)
    screen_height: int = Field(default=900, ge=0, le=16384)
    device_scale_factor: float = Field(default=1, ge=0, le=5)
    is_mobile: bool = False
    has_touch: bool = False
    navigator_platform: str = Field(default="", max_length=64)
    hardware_concurrency: int = Field(default=8, ge=0, le=256)
    device_memory: float = Field(default=8, ge=0, le=1024)
    color_scheme: ColorScheme = "light"
    extra_http_headers: dict[str, str] = Field(default_factory=dict)

    @field_validator(
        "user_agent", "accept_language", "locale", "timezone", "navigator_platform"
    )
    @classmethod
    def strip_identity_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("user_agent", "accept_language", "navigator_platform")
    @classmethod
    def reject_identity_newlines(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            raise ValueError("客户端信息不能包含换行")
        return value

    @field_validator("locale")
    @classmethod
    def validate_locale(cls, value: str) -> str:
        if value and ("_" in value or len(value) > 35):
            raise ValueError("locale 必须使用 BCP 47 格式，例如 zh-CN")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value:
            try:
                ZoneInfo(value)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("时区必须是合法的 IANA 时区，例如 Asia/Shanghai") from exc
        return value

    @field_validator("extra_http_headers")
    @classmethod
    def validate_identity_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_headers(value)


def validate_identity_dimensions(
    viewport_width: int,
    viewport_height: int,
    screen_width: int,
    screen_height: int,
) -> None:
    if bool(viewport_width) != bool(viewport_height):
        raise ValueError("视口宽度和高度必须同时填写")
    if bool(screen_width) != bool(screen_height):
        raise ValueError("屏幕宽度和高度必须同时填写")
    if (screen_width or screen_height) and not viewport_width:
        raise ValueError("填写屏幕尺寸时必须同时填写视口尺寸")
    if screen_width and viewport_width and screen_width < viewport_width:
        raise ValueError("屏幕宽度不能小于视口宽度")
    if screen_height and viewport_height and screen_height < viewport_height:
        raise ValueError("屏幕高度不能小于视口高度")


class BrowserProxyBase(BrowserIdentityFields):
    name: str = Field(min_length=1, max_length=255)
    proxy_enabled: bool = True
    window_mode: BrowserWindowMode = "default"
    protocol: ProxyProtocol = "http"
    host: str = Field(default="", max_length=255)
    port: int = Field(default=8080, ge=1, le=65535)
    username: str = ""
    enabled: bool = True
    remark: str = ""


class BrowserProxyCreate(BrowserProxyBase):
    password: str = ""


class BrowserProxyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    proxy_enabled: bool | None = None
    window_mode: BrowserWindowMode | None = None
    protocol: ProxyProtocol | None = None
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    user_agent: str | None = Field(default=None, max_length=1024)
    accept_language: str | None = Field(default=None, max_length=255)
    locale: str | None = Field(default=None, max_length=32)
    timezone: str | None = Field(default=None, max_length=64)
    viewport_width: int | None = Field(default=None, ge=0, le=16384)
    viewport_height: int | None = Field(default=None, ge=0, le=16384)
    screen_width: int | None = Field(default=None, ge=0, le=16384)
    screen_height: int | None = Field(default=None, ge=0, le=16384)
    device_scale_factor: float | None = Field(default=None, ge=0, le=5)
    is_mobile: bool | None = None
    has_touch: bool | None = None
    navigator_platform: str | None = Field(default=None, max_length=64)
    hardware_concurrency: int | None = Field(default=None, ge=0, le=256)
    device_memory: float | None = Field(default=None, ge=0, le=1024)
    color_scheme: ColorScheme | None = None
    extra_http_headers: dict[str, str] | None = None
    # 未传保持原密码；传空字符串清空
    password: str | None = None
    enabled: bool | None = None
    remark: str | None = None

    @field_validator(
        "user_agent", "accept_language", "locale", "timezone", "navigator_platform"
    )
    @classmethod
    def strip_identity_text(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("user_agent", "accept_language", "navigator_platform")
    @classmethod
    def reject_identity_newlines(cls, value: str | None) -> str | None:
        if isinstance(value, str) and ("\r" in value or "\n" in value):
            raise ValueError("客户端信息不能包含换行")
        return value

    @field_validator("locale")
    @classmethod
    def validate_locale(cls, value: str) -> str:
        if value and ("_" in value or len(value) > 35):
            raise ValueError("locale 必须使用 BCP 47 格式，例如 zh-CN")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value:
            try:
                ZoneInfo(value)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("时区必须是合法的 IANA 时区，例如 Asia/Shanghai") from exc
        return value

    @field_validator("extra_http_headers")
    @classmethod
    def validate_identity_headers(
        cls, value: dict[str, str] | None
    ) -> dict[str, str] | None:
        return _validate_headers(value) if value is not None else value


class BrowserProxyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    proxy_enabled: bool
    window_mode: BrowserWindowMode
    protocol: ProxyProtocol
    host: str
    port: int
    username: str
    has_password: bool
    user_agent: str
    accept_language: str
    locale: str
    timezone: str
    viewport_width: int
    viewport_height: int
    screen_width: int
    screen_height: int
    device_scale_factor: float
    is_mobile: bool
    has_touch: bool
    navigator_platform: str
    hardware_concurrency: int
    device_memory: float
    color_scheme: str
    extra_http_headers: dict[str, str]
    enabled: bool
    remark: str
    created_at: datetime
    updated_at: datetime


class ProxySettingOut(BaseModel):
    enabled: bool
    strategy: ProxyStrategy
    proxy_count: int
    enabled_count: int


class ProxySettingUpdate(BaseModel):
    enabled: bool | None = None
    strategy: ProxyStrategy | None = None
