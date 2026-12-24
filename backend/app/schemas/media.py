"""媒体数据模块出入参：账号、作品、定时采集任务、自定义看板。"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------- 媒体账号 ----------------


class PublicDouyinAccountCreate(BaseModel):
    profile_url: str = Field(min_length=1, max_length=2048)
    viewer_binding_id: int | None = Field(default=None, gt=0)


class PublicDouyinAccountOut(BaseModel):
    account_id: int
    schedule_id: int
    execution_id: int | None
    error: str = ""


class MediaAccountUpdate(BaseModel):
    account_name: str | None = Field(default=None, max_length=255)
    avatar_url: str | None = Field(default=None, max_length=1024)
    bio: str | None = None
    follower_count: int | None = Field(default=None, ge=0)
    following_count: int | None = Field(default=None, ge=0)


class MediaAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    binding_id: int | None
    platform: str
    platform_name: str
    account_id: str | None
    account_name: str
    avatar_url: str
    bio: str
    follower_count: int | None
    following_count: int | None
    works_count: int
    claimed_works_count: int | None
    total_play_count: int
    total_digg_count: int
    total_comment_count: int
    total_share_count: int
    total_collect_count: int
    latest_collection_at: datetime | None
    extra: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MediaAccountDetailOut(MediaAccountOut):
    binding_enabled: bool | None = None
    binding_probe_status: str = ""
    latest_work_at: datetime | None = None
    avg_play_count: float = 0


# ---------------- 媒体作品 ----------------


class MediaWorkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    media_account_id: int
    binding_id: int | None
    platform: str
    platform_name: str
    account_name: str
    work_id: str
    title: str
    description: str
    media_type: str
    duration_seconds: float
    image_count: int
    publish_at: datetime | None
    url: str
    cover_url: str
    play_count: int
    digg_count: int
    comment_count: int
    share_count: int
    collect_count: int
    missing_metrics: list[str] = Field(default_factory=list)
    first_collected_at: datetime
    last_collected_at: datetime
    created_at: datetime
    updated_at: datetime


class MediaWorkDetailOut(MediaWorkOut):
    raw: dict[str, Any]


class MediaWorkSummaryOut(BaseModel):
    play_count: int
    digg_count: int
    engagement: int


class MediaWorkPageOut(BaseModel):
    items: list[MediaWorkOut]
    total: int
    summary: MediaWorkSummaryOut


class MediaIngestResult(BaseModel):
    executions: int
    works_created: int
    works_updated: int
    accounts_affected: int


# ---------------- 定时采集任务 ----------------


class MediaScheduleBase(BaseModel):
    workspace_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=255)
    description: str = ""
    script_id: int = Field(gt=0)
    binding_id: int | None = Field(default=None, gt=0)
    media_account_id: int | None = Field(default=None, gt=0)
    platform: str = ""
    inputs: dict[str, Any] = Field(default_factory=dict)
    schedule_type: Literal["interval", "cron"] = "interval"
    interval_minutes: int = Field(default=360, ge=1, le=525600)
    cron_expr: str = ""
    enabled: bool = True
    deep_scan_enabled: bool = True
    deep_scan_interval_days: int = Field(default=7, ge=1, le=365)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("任务名称不能为空")
        return value


class MediaScheduleCreate(MediaScheduleBase):
    pass


class MediaScheduleUpdate(MediaScheduleBase):
    pass


class MediaScheduleOut(MediaScheduleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    next_run_at: datetime | None
    next_deep_scan_at: datetime | None = None
    supports_deep_scan: bool = False
    last_run_at: datetime | None
    last_execution_id: int | None
    last_status: str
    last_error: str
    created_at: datetime
    updated_at: datetime


class MediaTaskRunOut(BaseModel):
    id: int
    task_id: int
    execution_id: int | None
    trigger: str
    status: str
    error: str
    started_at: datetime
    finished_at: datetime | None
    execution_status: str | None = None
    execution_finished_at: datetime | None = None


class MediaTaskRunPageOut(BaseModel):
    items: list[MediaTaskRunOut]
    total: int


class MediaScheduleRunResponse(BaseModel):
    run_id: int
    execution_id: int | None
    status: str
    error: str = ""


class MediaScriptTemplateOut(BaseModel):
    key: str
    name: str
    platform: str
    platform_name: str
    description: str
    start_url: str
    inputs: list[dict[str, Any]]
    outputs: list[dict[str, Any]]
    code: str
    suggested_interval_minutes: int
    recommended_bindings: list[str] = Field(default_factory=list)


class MediaScriptTemplateCreate(BaseModel):
    workspace_id: int | None = Field(default=None, gt=0)
    binding_id: int | None = Field(default=None, gt=0)


# ---------------- 数据看板 ----------------


class DashboardWidget(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    type: Literal["stat", "bar", "line", "ranking", "accounts", "recent"]
    title: str = ""
    span: int = Field(default=6, ge=3, le=12)
    config: dict[str, Any] = Field(default_factory=dict)


class MediaDashboardBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = ""
    widgets: list[DashboardWidget] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("看板名称不能为空")
        return value


class MediaDashboardCreate(MediaDashboardBase):
    is_default: bool = False


class MediaDashboardUpdate(MediaDashboardBase):
    pass


class MediaDashboardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    is_default: bool
    widgets: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class MediaDashboardDuplicate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


# ---------------- 看板统计 ----------------


class MediaAnalyticsOut(BaseModel):
    totals: dict[str, Any]
    platforms: list[dict[str, Any]]
    accounts: list[dict[str, Any]]
    media_types: list[dict[str, Any]]
    trend: list[dict[str, Any]]
    top_works: list[dict[str, Any]]
    recent_works: list[dict[str, Any]]
    schedule: dict[str, Any]
    filters: dict[str, Any]
