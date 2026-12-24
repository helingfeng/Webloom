"""媒体数据模块：媒体账号、作品数据、定时采集任务与自定义数据看板。"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    BigInteger,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntUnsigned
from app.engine.media_fields import WORK_STAT_KEYS


class MediaAccount(Base):
    """媒体账号数据：与账号绑定关联，汇总作品统计。"""

    __tablename__ = "media_accounts"
    __table_args__ = (
        UniqueConstraint("binding_id", name="uq_media_accounts_binding"),
        {"comment": "媒体账号数据表"},
    )

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    binding_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, index=True, comment="关联账号绑定 ID"
    )
    platform: Mapped[str] = mapped_column(String(64), nullable=False, comment="平台标识")
    platform_name: Mapped[str] = mapped_column(
        String(255), default="", comment="平台显示名称"
    )
    account_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="平台账号 ID"
    )
    account_name: Mapped[str] = mapped_column(
        String(255), default="", comment="账号昵称"
    )
    avatar_url: Mapped[str] = mapped_column(
        String(1024), default="", comment="头像地址"
    )
    bio: Mapped[str] = mapped_column(Text, default="", comment="账号简介")
    follower_count: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="粉丝数（手动维护或采集）"
    )
    following_count: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="关注数（手动维护或采集）"
    )
    works_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="已入库作品数"
    )
    claimed_works_count: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True, comment="平台标记的账号作品总数"
    )
    total_play_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="作品累计播放数"
    )
    total_digg_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="作品累计点赞数"
    )
    total_comment_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="作品累计评论数"
    )
    total_share_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="作品累计分享数"
    )
    total_collect_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="作品累计收藏数"
    )
    latest_collection_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="最近一次作品采集时间"
    )
    extra: Mapped[dict] = mapped_column(
        JSON, default=dict, comment="扩展信息 JSON"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )


class MediaWork(Base):
    """媒体作品数据：按 (账号, 作品 ID) 幂等更新。"""

    __tablename__ = "media_works"
    __table_args__ = (
        UniqueConstraint(
            "media_account_id", "work_id", name="uq_media_works_account_work"
        ),
        {"comment": "媒体作品数据表"},
    )

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    media_account_id: Mapped[int] = mapped_column(
        BigIntUnsigned, nullable=False, index=True, comment="媒体账号数据 ID"
    )
    binding_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, comment="来源账号绑定 ID"
    )
    platform: Mapped[str] = mapped_column(String(64), default="", comment="平台标识")
    platform_name: Mapped[str] = mapped_column(
        String(255), default="", comment="平台显示名称"
    )
    account_name: Mapped[str] = mapped_column(
        String(255), default="", comment="作者昵称"
    )
    work_id: Mapped[str] = mapped_column(String(255), nullable=False, comment="作品 ID")
    title: Mapped[str] = mapped_column(Text, default="", comment="作品标题")
    description: Mapped[str] = mapped_column(Text, default="", comment="作品描述")
    media_type: Mapped[str] = mapped_column(
        String(32), default="", comment="作品类型：视频/图文/其他"
    )
    duration_seconds: Mapped[float] = mapped_column(
        Float, default=0, comment="视频时长（秒）"
    )
    image_count: Mapped[int] = mapped_column(
        Integer, default=0, comment="图片数量"
    )
    publish_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, index=True, comment="发布时间"
    )
    url: Mapped[str] = mapped_column(Text, default="", comment="作品链接")
    cover_url: Mapped[str] = mapped_column(String(2048), default="", comment="作品封面链接")
    play_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="播放数"
    )
    digg_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="点赞数"
    )
    comment_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="评论数"
    )
    share_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="分享数"
    )
    collect_count: Mapped[int] = mapped_column(
        BigIntUnsigned, default=0, comment="收藏数"
    )
    raw: Mapped[dict] = mapped_column(JSON, default=dict, comment="原始作品 JSON")
    first_collected_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="首次采集时间"
    )
    last_collected_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="最近采集时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )

    @property
    def missing_metrics(self) -> list[str]:
        if self.platform not in ("douyin", "douyin_creator") or self.binding_id is not None:
            return []
        raw = self.raw or {}
        return [
            name for name, aliases in WORK_STAT_KEYS.items()
            if not any(raw.get(key) not in (None, "") for key in aliases)
        ]


class MediaScheduleTask(Base):
    """定时采集任务：按固定间隔或 cron 表达式触发脚本执行。"""

    __tablename__ = "media_schedule_tasks"
    __table_args__ = {"comment": "媒体定时采集任务表"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    workspace_id: Mapped[int] = mapped_column(
        BigIntUnsigned, index=True, comment="所属项目空间 ID"
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="任务名称")
    description: Mapped[str] = mapped_column(Text, default="", comment="任务说明")
    script_id: Mapped[int] = mapped_column(
        BigIntUnsigned, index=True, comment="采集脚本 ID"
    )
    binding_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, comment="指定账号绑定 ID"
    )
    media_account_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, comment="关联媒体账号数据 ID"
    )
    platform: Mapped[str] = mapped_column(String(64), default="", comment="平台标识")
    inputs: Mapped[dict] = mapped_column(JSON, default=dict, comment="运行输入参数 JSON")
    deep_scan_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="1", comment="启用历史深扫"
    )
    deep_scan_interval_days: Mapped[int] = mapped_column(
        Integer, default=7, server_default="7", comment="历史深扫间隔天数"
    )
    collection_state: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="媒体采集进度")
    schedule_type: Mapped[str] = mapped_column(
        String(16), default="interval", comment="调度类型：interval-间隔/cron-表达式"
    )
    interval_minutes: Mapped[int] = mapped_column(
        Integer, default=360, comment="间隔分钟数（interval 类型）"
    )
    cron_expr: Mapped[str] = mapped_column(
        String(128), default="", comment="cron 表达式（5 段，cron 类型）"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用：1-启用/0-停用"
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="最近一次触发时间"
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="下次计划运行时间"
    )
    last_execution_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, comment="最近一次执行记录 ID"
    )
    last_status: Mapped[str] = mapped_column(
        String(16), default="", comment="最近一次运行状态"
    )
    last_error: Mapped[str] = mapped_column(
        Text, default="", comment="最近一次运行失败原因"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )


class MediaTaskRun(Base):
    """定时任务运行记录：关联一次脚本执行。"""

    __tablename__ = "media_task_runs"
    __table_args__ = {"comment": "媒体定时任务运行记录表"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    task_id: Mapped[int] = mapped_column(
        BigIntUnsigned, nullable=False, index=True, comment="定时任务 ID"
    )
    execution_id: Mapped[int | None] = mapped_column(
        BigIntUnsigned, nullable=True, index=True, comment="执行记录 ID"
    )
    trigger: Mapped[str] = mapped_column(
        String(16), default="schedule", comment="触发方式：schedule-定时/manual-手动"
    )
    status: Mapped[str] = mapped_column(
        String(16), default="pending", comment="触发时状态：pending/failed"
    )
    error: Mapped[str] = mapped_column(Text, default="", comment="提交失败原因")
    started_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="触发时间"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="结束时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )


class MediaDashboard(Base):
    """自定义数据看板：默认看板 + 自定义看板，配置组件列表。"""

    __tablename__ = "media_dashboards"
    __table_args__ = {"comment": "媒体自定义数据看板表"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="看板名称")
    description: Mapped[str] = mapped_column(Text, default="", comment="看板说明")
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否默认看板：1-是/0-否"
    )
    widgets: Mapped[list[dict]] = mapped_column(
        JSON, default=list, comment="组件配置列表 [{id,type,title,span,config}]"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )
