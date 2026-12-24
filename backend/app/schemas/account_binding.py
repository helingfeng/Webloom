from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class BindPlatformOut(BaseModel):
    """可扫码绑定的媒体平台。"""

    key: str
    name: str
    domain: str
    login_url: str
    description: str


class AccountBindingOut(BaseModel):
    """绑定结果元数据，不回传登录态明文。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    platform_name: str
    account_id: str | None
    account_name: str
    domain: str
    enabled: bool
    cookie_count: int
    storage_count: int
    probe_enabled: bool
    last_probe_at: datetime | None
    last_probe_status: str
    last_probe_error: str
    session_started_at: datetime
    created_at: datetime
    updated_at: datetime


class AccountBindingUpdate(BaseModel):
    enabled: bool | None = None
    probe_enabled: bool | None = None


class ProbeSettingOut(BaseModel):
    enabled: bool
    interval_seconds: int


class ProbeSettingUpdate(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = None


class BindingProbeRequest(BaseModel):
    probe_enabled: bool


class BindingSessionStartRequest(BaseModel):
    platform: str
    binding_id: int | None = Field(default=None, gt=0)


class BindingSessionConfirmRequest(BaseModel):
    account_id: str | None = Field(default=None, max_length=128)
    account_name: str = Field(default="", max_length=255)


class BindingSessionOut(BaseModel):
    session_id: int
    platform: str
    platform_name: str
    domain: str
    login_url: str
    status: str
    error: str
    viewport_width: int
    viewport_height: int
    account_id: str | None = None
    account_name: str = ""
    binding: AccountBindingOut | None = None


class BindingSessionInput(BaseModel):
    type: str
    x: float = 0
    y: float = 0
    button: str = "left"
    count: int = 1
    deltaX: float = 0
    deltaY: float = 0
    steps: int = 1
    text: str = ""
    key: str = ""
