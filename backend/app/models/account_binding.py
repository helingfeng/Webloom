from datetime import datetime
from sqlalchemy import Boolean, DateTime, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base, BigIntUnsigned


class AccountBinding(Base):
    """扫码绑定后的媒体平台账号登录态（Cookie + localStorage），仅元数据对外返回。"""

    __tablename__ = "account_bindings"
    __table_args__ = (
        UniqueConstraint("platform", "account_id", name="uq_account_bindings_platform_account"),
        {"comment": "媒体平台账号绑定登录态表"},
    )

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    platform: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="平台标识（内置媒体类型 key）"
    )
    platform_name: Mapped[str] = mapped_column(
        String(255), default="", comment="平台显示名称"
    )
    account_id: Mapped[str | None] = mapped_column(
        String(128), comment="平台账号 ID，未识别时为空"
    )
    account_name: Mapped[str] = mapped_column(
        String(255), default="", server_default="", comment="账号昵称或自定义名称"
    )
    domain: Mapped[str] = mapped_column(
        String(255), default="", comment="绑定域名（覆盖该域及其子域）"
    )
    # Playwright storage_state 结构：{"cookies": [...], "origins": [{"origin","localStorage"}]}
    # 本地单用户平台明文存储；列表与详情接口均不回传该字段。
    storage_state: Mapped[dict] = mapped_column(
        JSON, default=dict, comment="登录态快照 JSON（cookies/origins，不回传）"
    )
    cookie_count: Mapped[int] = mapped_column(
        Integer, default=0, comment="已保存的 Cookie 数量"
    )
    storage_count: Mapped[int] = mapped_column(
        Integer, default=0, comment="已保存的 localStorage 条目数量"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用：1-启用/0-停用"
    )
    probe_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否开启登录态探针保活：1-开启/0-关闭"
    )
    last_probe_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="最近一次探针时间"
    )
    last_probe_status: Mapped[str] = mapped_column(
        String(16), default="", comment="最近探针结果：空-未探测/ok/invalid/error"
    )
    last_probe_error: Mapped[str] = mapped_column(
        Text, default="", comment="最近探针失败原因"
    )
    session_started_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="本次登录态绑定的开始时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )


class AccountProbeSetting(Base):
    """账号探针保活全局设置（固定单行）。"""

    __tablename__ = "account_probe_settings"
    __table_args__ = {"comment": "账号探针保活设置（固定单行）"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="固定主键 1")
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用自动探针保活"
    )
    interval_seconds: Mapped[int] = mapped_column(
        Integer, default=300, comment="探针间隔秒数（默认 300 秒 = 5 分钟）"
    )
