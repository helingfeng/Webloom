from datetime import datetime
from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base, BigIntUnsigned


class BrowserProxy(Base):
    """浏览器代理配置（供脚本执行与浏览器模拟轮询/随机使用）。"""

    __tablename__ = "browser_proxies"
    __table_args__ = {"comment": "浏览器代理配置表"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="主键")
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="代理名称")
    proxy_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), comment="是否使用网络代理：1-代理/0-直连"
    )
    window_mode: Mapped[str] = mapped_column(
        String(16), default="default", server_default="default",
        comment="窗口模式：default-场景默认/headed-有窗口/headless-无头",
    )
    protocol: Mapped[str] = mapped_column(
        String(16), default="http", comment="协议：http/https/socks5"
    )
    host: Mapped[str] = mapped_column(String(255), nullable=False, comment="代理主机")
    port: Mapped[int] = mapped_column(Integer, default=8080, comment="代理端口")
    username: Mapped[str] = mapped_column(
        String(255), default="", comment="认证用户名（可为空）"
    )
    # 本地单用户平台明文存储；列表接口不回传密码，仅回传 has_password。
    password: Mapped[str] = mapped_column(
        Text, default="", comment="认证密码（可为空，不回传）"
    )
    # 客户端信息与代理绑定；轮询/随机选中代理时整套身份一起生效。
    user_agent: Mapped[str] = mapped_column(
        String(1024), default="", comment="User-Agent；空值自动使用去 Headless 的 Chrome UA"
    )
    accept_language: Mapped[str] = mapped_column(
        String(255), default="zh-CN,zh;q=0.9", comment="Accept-Language 请求头"
    )
    locale: Mapped[str] = mapped_column(
        String(32), default="zh-CN", comment="浏览器语言，如 zh-CN"
    )
    timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Shanghai", comment="IANA 时区，如 Asia/Shanghai"
    )
    viewport_width: Mapped[int] = mapped_column(
        Integer, default=1440, comment="页面视口宽度"
    )
    viewport_height: Mapped[int] = mapped_column(
        Integer, default=900, comment="页面视口高度"
    )
    screen_width: Mapped[int] = mapped_column(
        Integer, default=1440, comment="屏幕宽度"
    )
    screen_height: Mapped[int] = mapped_column(
        Integer, default=900, comment="屏幕高度"
    )
    device_scale_factor: Mapped[float] = mapped_column(
        Float, default=1, comment="设备像素比 DPR"
    )
    is_mobile: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否模拟移动端"
    )
    has_touch: Mapped[bool] = mapped_column(
        Boolean, default=False, comment="是否启用触摸能力"
    )
    navigator_platform: Mapped[str] = mapped_column(
        String(64), default="", comment="navigator.platform 值"
    )
    hardware_concurrency: Mapped[int] = mapped_column(
        Integer, default=8, comment="navigator.hardwareConcurrency"
    )
    device_memory: Mapped[float] = mapped_column(
        Float, default=8, comment="navigator.deviceMemory（GB）"
    )
    color_scheme: Mapped[str] = mapped_column(
        String(16), default="light", comment="配色偏好 light/dark/no-preference"
    )
    extra_http_headers: Mapped[dict] = mapped_column(
        JSON, default=dict, comment="附加 HTTP 请求头（JSON）"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用：1-启用/0-停用"
    )
    remark: Mapped[str] = mapped_column(Text, default="", comment="备注")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, comment="更新时间"
    )

    @property
    def has_password(self) -> bool:
        return bool(self.password)


class BrowserProxySetting(Base):
    """浏览器代理使用策略（固定单行）。"""

    __tablename__ = "browser_proxy_settings"
    __table_args__ = {"comment": "浏览器代理使用策略设置（固定单行）"}

    id: Mapped[int] = mapped_column(BigIntUnsigned, primary_key=True, comment="固定主键 1")
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, comment="是否启用浏览器代理：1-启用/0-直连"
    )
    strategy: Mapped[str] = mapped_column(
        String(16), default="round_robin", comment="选择策略：random-随机/round_robin-轮询"
    )
    cursor: Mapped[int] = mapped_column(
        Integer, default=0, comment="轮询游标（上次使用的代理序号）"
    )
