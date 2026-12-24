"""媒体平台账号扫码绑定：打开平台登录页 → 人工扫码 → 保存 Cookie/localStorage 登录态。

绑定结果存入 account_bindings 表（Playwright storage_state 结构），脚本执行、
探索、试跑与录制时按域名自动注入，无需手动填写 Cookie / localStorage 全局变量。
"""

import asyncio
import base64
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError, Page
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.engine.browser import BrowserOptions, create_browser_context, launch_browser
from app.engine.domains import normalize_domain
from app.models.account_binding import AccountBinding, AccountProbeSetting
from app.services.account_profile import AccountProfile, AccountProfileCapture, normalize_profile
from app.services.browser_setting_service import get_browser_options


@dataclass(frozen=True)
class BindPlatform:
    key: str
    name: str
    domain: str
    login_url: str
    description: str = ""
    # 出现任一非空 Cookie 即视为登录成功（需作用于平台域名）
    success_cookies: tuple[str, ...] = ()
    numeric_account_id_cookie: str = ""
    probe_url: str | None = None


PLATFORMS: dict[str, BindPlatform] = {
    p.key: p
    for p in (
        BindPlatform(
            key="douyin_creator",
            name="抖音创作者平台",
            domain="creator.douyin.com",
            login_url="https://creator.douyin.com/",
            description="扫码登录抖音创作者中心，保存抖音域下登录 Cookie 与 localStorage。",
            success_cookies=("sessionid", "sessionid_ss", "sid_tt"),
        ),
        BindPlatform(
            key="douyin",
            name="抖音（主站）",
            domain="www.douyin.com",
            login_url="https://www.douyin.com/",
            description="扫码登录抖音主站。",
            success_cookies=("sessionid", "sessionid_ss", "sid_tt"),
        ),
        BindPlatform(
            key="xiaohongshu_creator",
            name="小红书创作者平台",
            domain="creator.xiaohongshu.com",
            login_url="https://creator.xiaohongshu.com/login",
            description="扫码登录小红书创作服务平台。",
            success_cookies=("access-token-creator.xiaohongshu.com", "web_session"),
        ),
        BindPlatform(
            key="bilibili_creator",
            name="哔哩哔哩创作中心",
            domain="member.bilibili.com",
            login_url="https://member.bilibili.com/platform/home",
            description="扫码登录 B 站创作中心。",
            success_cookies=("SESSDATA",),
            numeric_account_id_cookie="DedeUserID",
        ),
        BindPlatform(
            key="weixin_channels",
            name="微信视频号助手",
            domain="channels.weixin.qq.com",
            login_url="https://channels.weixin.qq.com/login.html",
            probe_url="https://channels.weixin.qq.com/platform/post/list",
            description="扫码登录视频号助手。",
            success_cookies=("sessionid",),
        ),
    )
}

SESSION_TIMEOUT_SECONDS = 300


def platform_options() -> list[dict]:
    return [
        {
            "key": p.key,
            "name": p.name,
            "domain": p.domain,
            "login_url": p.login_url,
            "description": p.description,
        }
        for p in PLATFORMS.values()
    ]


def _match_domain(configured: str, host: str) -> bool:
    """configured 域名生效于 host（相等或为其父域）。"""
    try:
        domain = normalize_domain(configured)
        target = normalize_domain(host)
    except ValueError:
        return False
    return not domain or target == domain or target.endswith("." + domain)


def _applies_to_platform(cookie_domain: str, platform_domain: str) -> bool:
    domain = (cookie_domain or "").lstrip(".").lower().rstrip(".")
    platform = platform_domain.lower().rstrip(".")
    if not domain:
        return False
    return platform == domain or platform.endswith("." + domain)


# ---------------- 数据库 ----------------


async def list_bindings(db: AsyncSession) -> list[AccountBinding]:
    return list(
        (
            await db.execute(select(AccountBinding).order_by(AccountBinding.id))
        ).scalars()
    )


async def get_binding(db: AsyncSession, binding_id: int) -> AccountBinding | None:
    return await db.get(AccountBinding, binding_id)


async def update_binding_enabled(
    db: AsyncSession, binding: AccountBinding, enabled: bool
) -> AccountBinding:
    binding.enabled = enabled
    await db.commit()
    await db.refresh(binding)
    return binding


async def delete_binding(db: AsyncSession, binding: AccountBinding) -> None:
    await db.delete(binding)
    await db.commit()


def _clean_storage_state(platform_domain: str, storage_state: dict) -> dict:
    cookies = [
        c
        for c in storage_state.get("cookies", [])
        if c.get("name")
        and c.get("value")
        and _applies_to_platform(c.get("domain", ""), platform_domain)
    ]
    origins = []
    for origin in storage_state.get("origins", []):
        origin_url = origin.get("origin", "")
        host = normalize_domain(urlsplit(origin_url).hostname or "")
        if not host or not (
            host == platform_domain or host.endswith("." + platform_domain)
        ):
            continue
        items = [
            {"name": item.get("name"), "value": item.get("value", "")}
            for item in origin.get("localStorage", [])
            if item.get("name")
        ]
        if items:
            origins.append({"origin": origin["origin"], "localStorage": items})
    return {"cookies": cookies, "origins": origins}


async def save_binding(
    db: AsyncSession,
    platform: BindPlatform,
    storage_state: dict,
    *,
    account_id: str | None = None,
    account_name: str = "",
    binding_id: int | None = None,
) -> AccountBinding:
    binding = (
        await db.scalar(select(AccountBinding).where(AccountBinding.id == binding_id).with_for_update())
        if binding_id is not None else None
    )
    if binding_id is not None and (binding is None or binding.platform != platform.key):
        raise ValueError("要重新绑定的账号不存在，或不属于当前平台")
    if binding is not None and binding.account_id and binding.account_id != account_id:
        raise ValueError("登录的账号 ID 与原绑定不一致，请使用原账号重新登录")

    platform_domain = normalize_domain(platform.domain)
    cleaned = _clean_storage_state(platform_domain, storage_state)
    if binding is None:
        binding = AccountBinding(platform=platform.key)
        db.add(binding)
    binding.account_id = account_id
    binding.account_name = account_name
    binding.platform_name = platform.name
    binding.domain = platform_domain
    binding.storage_state = cleaned
    binding.cookie_count = len(cleaned["cookies"])
    binding.storage_count = sum(len(origin["localStorage"]) for origin in cleaned["origins"])
    binding.enabled = True
    # 首次绑定和重新绑定都开启一个新的登录会话；探针刷新不重置该时间。
    binding.session_started_at = datetime.now()
    binding.last_probe_at = None
    binding.last_probe_status = ""
    binding.last_probe_error = ""
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if account_id is not None and await db.scalar(
            select(AccountBinding.id).where(
                AccountBinding.platform == platform.key,
                AccountBinding.account_id == account_id,
            )
        ) is not None:
            raise ValueError("该平台账号已绑定，请从对应账号行重新绑定") from exc
        raise
    await db.refresh(binding)
    return binding


async def get_active_bindings(
    db: AsyncSession, host: str, binding_ids: list[int] | None = None
) -> list[AccountBinding]:
    """显式选中账号优先；自动匹配每个平台只取最早启用的绑定。"""
    if not host and not binding_ids:
        return []
    query = select(AccountBinding).where(AccountBinding.enabled.is_(True))
    if binding_ids:
        query = query.where(AccountBinding.id.in_(binding_ids))
    chosen: dict[str, AccountBinding] = {}
    for row in (await db.scalars(query.order_by(AccountBinding.id))).all():
        if not binding_ids and not _match_domain(row.domain or "", host):
            continue
        if binding_ids and row.platform in chosen:
            raise ValueError(f"同一平台只能选择一个绑定账号：{row.platform_name}")
        chosen.setdefault(row.platform, row)
    return list(chosen.values())


# ---------------- 探针保活 ----------------

DEFAULT_PROBE_INTERVAL_SECONDS = 300


async def get_probe_setting(db: AsyncSession) -> tuple[bool, int]:
    row = await db.get(AccountProbeSetting, 1)
    if row is None:
        return True, DEFAULT_PROBE_INTERVAL_SECONDS
    return bool(row.enabled), int(row.interval_seconds or DEFAULT_PROBE_INTERVAL_SECONDS)


async def update_probe_setting(
    db: AsyncSession, enabled: bool | None = None, interval_seconds: int | None = None
) -> tuple[bool, int]:
    row = await db.get(AccountProbeSetting, 1)
    if row is None:
        row = AccountProbeSetting(
            id=1, enabled=True, interval_seconds=DEFAULT_PROBE_INTERVAL_SECONDS
        )
        db.add(row)
    if enabled is not None:
        row.enabled = enabled
    if interval_seconds is not None:
        if interval_seconds < 30 or interval_seconds > 86400:
            raise ValueError("探针间隔需在 30 秒到 86400 秒之间")
        row.interval_seconds = interval_seconds
    await db.commit()
    return bool(row.enabled), int(row.interval_seconds)


async def set_binding_probe_enabled(
    db: AsyncSession, binding: AccountBinding, enabled: bool
) -> AccountBinding:
    binding.probe_enabled = enabled
    await db.commit()
    await db.refresh(binding)
    return binding


async def probe_binding(binding_id: int) -> AccountBinding | None:
    """以保存的登录态访问平台探测页，判定会话并回写刷新后的状态。"""
    async with AsyncSessionLocal() as db:
        binding = await db.get(AccountBinding, binding_id)
        if binding is None:
            return None
        platform = PLATFORMS.get(binding.platform)
        state = dict(binding.storage_state or {})
        account_id = binding.account_id
        session_started_at = binding.session_started_at
    if platform is None:
        return None
    resource = None
    status, error = "ok", ""
    refreshed: dict | None = None
    try:
        options: BrowserOptions = await get_browser_options()
        options = await options.resolve_identity()
        resource = await launch_browser(options)
        context = await create_browser_context(
            resource.browser,
            options,
            context_options={
                "viewport": {"width": 1280, "height": 800},
                "locale": options.locale or "zh-CN",
            },
        )
        cookies = [
            {k: v for k, v in c.items() if k in ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite")}
            for c in state.get("cookies", [])
            if c.get("name") and c.get("value") and c.get("domain")
        ]
        if cookies:
            await context.add_cookies(cookies)
        for origin in state.get("origins", []):
            if isinstance(origin, dict) and origin.get("origin") and origin.get("localStorage"):
                storage = {
                    item["name"]: item.get("value", "")
                    for item in origin["localStorage"]
                    if item.get("name")
                }
                if storage:
                    await context.add_init_script(
                        "if (location.origin === " + json.dumps(origin["origin"]) + ") { for (const [k,v] of Object.entries(" + json.dumps(storage) + ")) localStorage.setItem(k,v); }"
                    )
        page = await context.new_page()
        profile_capture = AccountProfileCapture(context, platform.key)
        http_status = 0
        try:
            response = await page.goto(
                platform.probe_url or platform.login_url,
                wait_until="domcontentloaded",
                timeout=30000,
            )
            http_status = response.status if response is not None else 0
            if http_status not in (401, 403, 429, 503):
                if platform.probe_url:
                    await profile_capture.wait(8)
                else:
                    await asyncio.sleep(2)
        except Exception as exc:
            status, error = "error", f"访问平台失败：{exc}"
        if status == "ok":
            current_cookies = await context.cookies()
            observed_id = profile_capture.profile.account_id
            has_login_cookie = _login_cookie_present(current_cookies, platform)
            if http_status in (429, 503):
                status, error = "error", f"平台暂时无法探测（HTTP {http_status}）"
            elif (
                http_status in (401, 403)
                or not _on_account_page(page.url, platform)
                or not (has_login_cookie or observed_id)
            ):
                status, error = "invalid", "登录态已失效，请重新绑定账号"
            elif platform.probe_url and not observed_id:
                status, error = "error", "作品管理页未返回账号资料，暂无法确认登录状态"
            elif platform.probe_url and account_id and observed_id and account_id != observed_id:
                status, error = "invalid", "探测到的账号与绑定账号不一致，请重新绑定原账号"
            else:
                refreshed = _clean_storage_state(
                    normalize_domain(platform.domain), await context.storage_state()
                )
    except Exception as exc:
        status, error = "error", f"探针执行失败：{exc}"
    finally:
        if resource is not None:
            try:
                await resource.close()
            except Exception:
                pass
    async with AsyncSessionLocal() as db:
        binding = await db.scalar(
            select(AccountBinding).where(AccountBinding.id == binding_id).with_for_update()
        )
        if (
            binding is None or (binding.storage_state or {}) != state
            or binding.account_id != account_id or binding.session_started_at != session_started_at
        ):
            return binding
        if refreshed is not None:
            # 保留页面未重写的 localStorage，合并本次刷新结果。
            origins = {origin["origin"]: origin for origin in state.get("origins", []) if origin.get("origin")}
            origins.update({origin["origin"]: origin for origin in refreshed["origins"]})
            binding.storage_state = {"cookies": refreshed["cookies"], "origins": list(origins.values())}
            binding.cookie_count = len(refreshed["cookies"])
            binding.storage_count = sum(len(origin["localStorage"]) for origin in origins.values())
        binding.last_probe_at = datetime.now()
        binding.last_probe_status = status
        binding.last_probe_error = error
        await db.commit()
        await db.refresh(binding)
        return binding


async def run_due_probes() -> list[int]:
    """探测到期的绑定账号；返回本次探测的 binding id 列表。"""
    async with AsyncSessionLocal() as db:
        enabled, interval = await get_probe_setting(db)
        if not enabled:
            return []
        rows = list(
            (await db.execute(select(AccountBinding).where(AccountBinding.enabled.is_(True), AccountBinding.probe_enabled.is_(True)))).scalars()
        )
    now = datetime.now()
    due: list[int] = []
    for row in rows:
        if row.last_probe_at is None or (now - row.last_probe_at).total_seconds() >= interval:
            due.append(row.id)
    done = []
    for binding_id in due:
        try:
            result = await probe_binding(binding_id)
            if result is not None:
                done.append(binding_id)
        except Exception:
            pass
    return done


_probe_task: asyncio.Task | None = None


async def _probe_loop():
    while True:
        try:
            await run_due_probes()
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(10)


def start_probe_loop():
    global _probe_task
    if _probe_task is None or _probe_task.done():
        _probe_task = asyncio.create_task(_probe_loop())


async def stop_probe_loop():
    global _probe_task
    if _probe_task is not None:
        _probe_task.cancel()
        try:
            await _probe_task
        except (asyncio.CancelledError, Exception):
            pass
        _probe_task = None


# ---------------- 扫码会话 ----------------


@dataclass
class BindingSession:
    id: int
    platform: BindPlatform
    frame_file: Path
    binding_id: int | None = None
    status: str = "waiting"  # waiting | confirming | success | failed | cancelled
    error: str = ""
    binding: AccountBinding | None = None
    profile: AccountProfile = field(default_factory=AccountProfile)
    started_at: datetime = field(default_factory=datetime.now)
    finished_at: datetime | None = None
    viewport_width: int = 1280
    viewport_height: int = 860
    _task: asyncio.Task | None = None
    _resource: object | None = None
    _page: object | None = None
    _input_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _confirm_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _confirmed: asyncio.Event = field(default_factory=asyncio.Event)
    _storage_state: dict | None = field(default=None, repr=False)


_sessions: dict[int, BindingSession] = {}
_next_id = 1
_locks: dict[str, asyncio.Lock] = {}


async def start_binding_session(
    platform_key: str, binding_id: int | None = None
) -> BindingSession:
    global _next_id
    platform = PLATFORMS.get(platform_key)
    if platform is None:
        raise ValueError("不支持的媒体平台")
    if binding_id is not None:
        async with AsyncSessionLocal() as db:
            binding = await get_binding(db, binding_id)
            if binding is None or binding.platform != platform_key:
                raise ValueError("要重新绑定的账号不存在，或不属于当前平台")
    lock = _locks.setdefault(platform_key, asyncio.Lock())
    if lock.locked() or any(
        existing.platform.key == platform_key and existing.status in {"waiting", "confirming"}
        for existing in _sessions.values()
    ):
        raise ValueError("该平台已有绑定会话正在进行，请先取消或等待完成")
    session_id = _next_id
    _next_id += 1
    frame_file = settings.executions_dir / f"binding_frame_{session_id}.jpg"
    frame_file.unlink(missing_ok=True)
    session = BindingSession(
        id=session_id, platform=platform, frame_file=frame_file, binding_id=binding_id
    )
    _sessions[session_id] = session
    session._task = asyncio.create_task(_run_session(session, lock))
    return session


def get_session(session_id: int) -> BindingSession | None:
    return _sessions.get(session_id)


async def cancel_session(session: BindingSession) -> BindingSession:
    async with session._confirm_lock:
        if session.status in {"waiting", "confirming"}:
            session.status = "cancelled"
            session.finished_at = datetime.now()
            if session._task and not session._task.done():
                session._task.cancel()
        task = session._task if session.status == "cancelled" else None
    if task and not task.done():
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    return session


async def confirm_binding_session(
    session: BindingSession, account_id: str | None, account_name: str
) -> BindingSession:
    async with session._confirm_lock:
        if session.status == "success":
            return session
        if session.status != "confirming" or session._storage_state is None:
            raise ValueError("当前绑定会话尚未登录或已结束")
        account_id = (account_id or "").strip() or None
        account_name = account_name.strip()
        if session.profile.account_id:
            if account_id and account_id != session.profile.account_id:
                raise ValueError("账号 ID 与登录页面识别到的账号不一致")
            account_id = session.profile.account_id
        if not account_id or not account_name:
            raise ValueError("请填写平台账号 ID 和账号名称")
        if account_id and any(char.isspace() or not char.isprintable() for char in account_id):
            raise ValueError("平台账号 ID 不能包含空白或控制字符")
        await _persist_session_binding(session, session._storage_state, account_id, account_name)
        return session


async def _persist_session_binding(
    session: BindingSession, state: dict, account_id: str, account_name: str
) -> None:
    async with AsyncSessionLocal() as db:
        session.binding = await save_binding(
            db, session.platform, state, account_id=account_id,
            account_name=account_name, binding_id=session.binding_id,
        )
    session._storage_state = None
    session.status = "success"
    session.finished_at = datetime.now()
    session._confirmed.set()


async def _read_account_profile(page: Page, platform: BindPlatform, cookies: list[dict]) -> AccountProfile:
    """从当前账号的页面标记和明确的数字账号 ID 读取展示元数据。"""
    account_id = next(
        (
            cookie["value"] for cookie in cookies
            if platform.numeric_account_id_cookie
            and cookie.get("name") == platform.numeric_account_id_cookie
            and _applies_to_platform(cookie.get("domain", ""), platform.domain)
            and (value := cookie.get("value", "")).isascii() and value.isdecimal()
            and len(value) <= 128
        ),
        None,
    )
    if not _match_domain(platform.domain, urlsplit(page.url).hostname or ""):
        return AccountProfile(account_id=account_id)
    try:
        profile = await page.evaluate("""() => {
            const self = [...document.querySelectorAll('[data-current-user], a[rel~="me"]')]
                .find(element => element.getClientRects().length && element.checkVisibility())
            if (!self) return {}
            const label = self.querySelector('[itemprop="name"]')
            return {
                id: self.getAttribute('data-account-id') || '',
                name: self.getAttribute('data-account-name') || label?.textContent
                    || self.innerText || self.getAttribute('aria-label') || '',
            }
        }""")
    except PlaywrightError:
        return AccountProfile(account_id=account_id)
    page_profile = normalize_profile(profile.get("id"), profile.get("name"))
    if account_id and page_profile.account_id and page_profile.account_id != account_id:
        return AccountProfile(account_id=account_id)
    return AccountProfile(account_id or page_profile.account_id, page_profile.account_name)


async def close_all() -> None:
    for session in list(_sessions.values()):
        await cancel_session(session)


def _login_cookie_present(
    cookies: list[dict], platform: BindPlatform
) -> bool:
    names = set(platform.success_cookies)
    if not names:
        return False
    for cookie in cookies:
        if (
            cookie.get("name") in names
            and cookie.get("value")
            and _applies_to_platform(cookie.get("domain", ""), platform.domain)
        ):
            return True
    return False


def _on_account_page(page_url: str, platform: BindPlatform) -> bool:
    page = urlsplit(page_url)
    if not _match_domain(platform.domain, page.hostname or ""):
        return False
    return page.path.rstrip("/") not in {
        "/login", "/login.html", "/platform/login", "/platform/login-for-iframe",
        "/website-login/error",
    }


async def _start_screencast(context, page, frame_file: Path) -> object | None:
    try:
        cdp = await context.new_cdp_session(page)
        # 高分辨率画面：二维码、验证码需清晰可扫/可辨认；配合前端点击坐标换算支持鼠标交互。
        await cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 88, "maxWidth": 1600, "maxHeight": 1600},
        )

        def on_frame(event):
            try:
                # 原子替换：先写临时文件再 rename，避免 HTTP 读取到半截 JPEG / 长度不一致
                tmp_file = frame_file.with_suffix(".tmp")
                tmp_file.write_bytes(base64.b64decode(event["data"]))
                tmp_file.replace(frame_file)
                asyncio.get_running_loop().create_task(
                    cdp.send(
                        "Page.screencastFrameAck", {"sessionId": event["sessionId"]}
                    )
                )
            except Exception:
                pass

        cdp.on("Page.screencastFrame", on_frame)
        return cdp
    except Exception:
        return None


async def send_input(session: BindingSession, payload: dict) -> None:
    """把前端内置浏览器画面上的鼠标/键盘操作转发到绑定会话页面。"""
    page = session._page
    if page is None or session.status != "waiting":
        raise ValueError("绑定会话未开始或已结束")
    kind = payload.get("type")
    async with session._input_lock:
        try:
            if kind == "click":
                await page.mouse.click(
                    float(payload.get("x", 0)),
                    float(payload.get("y", 0)),
                    button=str(payload.get("button", "left")),
                    click_count=int(payload.get("count", 1)),
                )
            elif kind == "move":
                await page.mouse.move(
                    float(payload.get("x", 0)),
                    float(payload.get("y", 0)),
                    steps=int(payload.get("steps", 1)),
                )
            elif kind == "down":
                await page.mouse.move(float(payload.get("x", 0)), float(payload.get("y", 0)))
                await page.mouse.down(button=str(payload.get("button", "left")))
            elif kind == "up":
                await page.mouse.up(button=str(payload.get("button", "left")))
            elif kind == "wheel":
                await page.mouse.wheel(
                    float(payload.get("deltaX", 0)), float(payload.get("deltaY", 0))
                )
            elif kind == "type":
                text = str(payload.get("text", ""))
                if text:
                    await page.keyboard.insert_text(text)
            elif kind == "key":
                key = str(payload.get("key", ""))
                if not key:
                    raise ValueError("缺少按键")
                await page.keyboard.press(key)
            elif kind == "back":
                await page.go_back()
            elif kind == "forward":
                await page.go_forward()
            elif kind == "reload":
                await page.reload()
            else:
                raise ValueError("不支持的交互操作")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"页面交互失败：{exc}") from exc


async def _run_session(session: BindingSession, lock: asyncio.Lock) -> None:
    async with lock:
        platform = session.platform
        resource = None
        try:
            options: BrowserOptions = await get_browser_options()
            options = await options.resolve_identity()
            resource = await launch_browser(options)
            session._resource = resource
            context = await create_browser_context(
                resource.browser,
                options,
                context_options={
                    "viewport": {
                        "width": session.viewport_width,
                        "height": session.viewport_height,
                    },
                    "device_scale_factor": options.device_scale_factor or 2,
                    "locale": options.locale or "zh-CN",
                },
            )
            page = await context.new_page()
            session._page = page
            profile_capture = AccountProfileCapture(context, platform.key)
            await page.goto(platform.login_url, wait_until="domcontentloaded", timeout=30000)
            await _start_screencast(context, page, session.frame_file)

            deadline = datetime.now().timestamp() + SESSION_TIMEOUT_SECONDS
            while session.status == "waiting":
                if datetime.now().timestamp() > deadline:
                    session.status = "failed"
                    session.error = "等待扫码超时，请重新发起绑定"
                    break
                if page.is_closed():
                    session.status = "failed"
                    session.error = "登录窗口已关闭，请重新发起绑定"
                    break
                try:
                    cookies = await context.cookies()
                except Exception:
                    cookies = []
                if (
                    (_login_cookie_present(cookies, platform) or profile_capture.profile.account_id)
                    and _on_account_page(page.url, platform)
                ):
                    # 等待 SPA 完成登录后写入的 localStorage / 其余 Cookie
                    await asyncio.sleep(2)
                    try:
                        await page.wait_for_load_state("domcontentloaded", timeout=5000)
                    except Exception:
                        pass
                    await profile_capture.wait(4)
                    state = await context.storage_state()
                    captured = profile_capture.profile
                    cleaned_state = _clean_storage_state(platform.domain, state)
                    if not (
                        _on_account_page(page.url, platform)
                        and (
                            _login_cookie_present(cleaned_state["cookies"], platform)
                            or captured.account_id and (cleaned_state["cookies"] or cleaned_state["origins"])
                        )
                    ):
                        await asyncio.sleep(1)
                        continue
                    session.profile = captured
                    if not captured.complete:
                        page_profile = await _read_account_profile(page, platform, cleaned_state["cookies"])
                        if not captured.account_id or page_profile.account_id in (None, captured.account_id):
                            session.profile = AccountProfile(
                                captured.account_id or page_profile.account_id,
                                captured.account_name or page_profile.account_name,
                            )
                    async with session._confirm_lock:
                        if session.profile.account_id and session.profile.account_name:
                            await _persist_session_binding(
                                session, state, session.profile.account_id, session.profile.account_name
                            )
                            break
                        session._storage_state = state
                        session.status = "confirming"
                    try:
                        await asyncio.wait_for(session._confirmed.wait(), SESSION_TIMEOUT_SECONDS)
                    except TimeoutError:
                        async with session._confirm_lock:
                            if session.status == "confirming":
                                session.status = "failed"
                                session.error = "确认账号信息超时，请重新发起绑定"
                    break
                await asyncio.sleep(1)
            session.finished_at = datetime.now()
        except asyncio.CancelledError:
            session.status = "cancelled"
            session.finished_at = datetime.now()
            raise
        except Exception as exc:
            session.status = "failed"
            session.error = f"绑定失败：{exc}"
            session.finished_at = datetime.now()
        finally:
            session._storage_state = None
            if resource is not None:
                try:
                    await resource.close()
                except Exception:
                    pass
            session._resource = None
            session._page = None
            try:
                session.frame_file.unlink(missing_ok=True)
            except OSError:
                pass
