"""账号扫码绑定：平台列表、登录态过滤、全局注入合并、HTTP 契约与真实浏览器扫码流程。"""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateTable

from app.database import get_db
from app.main import app
from app.schemas.global_variable import GlobalVariableCreate
from app.services import account_binding_service as binding_service
from app.models.account_binding import AccountBinding
from app.services import global_variable_service
from app.services.account_profile import AccountProfile, PROFILE_ENDPOINTS


def _state(**overrides) -> dict:
    state = {
        "cookies": [
            {
                "name": "sessionid",
                "value": "bound-secret",
                "domain": ".douyin.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            },
            {
                "name": "other",
                "value": "x",
                "domain": ".example.com",
                "path": "/",
            },
        ],
        "origins": [
            {
                "origin": "https://creator.douyin.com",
                "localStorage": [{"name": "token", "value": "bound-token"}],
            },
            {
                "origin": "https://www.example.com",
                "localStorage": [{"name": "x", "value": "1"}],
            },
        ],
    }
    state.update(overrides)
    return state


def test_platform_options_include_douyin_creator():
    keys = {p["key"] for p in binding_service.platform_options()}
    assert "douyin_creator" in keys
    douyin = next(p for p in binding_service.platform_options() if p["key"] == "douyin_creator")
    assert douyin["name"] == "抖音创作者平台"
    assert douyin["domain"] == "creator.douyin.com"
    assert douyin["login_url"].startswith("https://")


async def test_save_binding_filters_to_platform_domain_and_rebinds_only_target(db):
    platform = binding_service.PLATFORMS["douyin_creator"]
    binding = await binding_service.save_binding(db, platform, _state(), account_id="1001")
    assert binding.platform == "douyin_creator"
    assert binding.domain == "creator.douyin.com"
    assert binding.cookie_count == 1 and binding.storage_count == 1
    saved = binding.storage_state
    assert [c["name"] for c in saved["cookies"]] == ["sessionid"]
    assert saved["origins"] == [
        {
            "origin": "https://creator.douyin.com",
            "localStorage": [{"name": "token", "value": "bound-token"}],
        }
    ]
    updated = await binding_service.save_binding(
        db,
        platform,
        {
            "cookies": [{"name": "sid_tt", "value": "new", "domain": "creator.douyin.com"}],
            "origins": [],
        },
        binding_id=binding.id,
        account_id="1001",
    )
    assert updated.id == binding.id
    assert updated.cookie_count == 1 and updated.storage_count == 0
    assert updated.session_started_at >= binding.session_started_at
    rows = await binding_service.list_bindings(db)
    assert len(rows) == 1
    alternate = await binding_service.save_binding(
        db, platform, _state(), account_id="1002", account_name="另一个账号"
    )
    assert alternate.id != updated.id
    with pytest.raises(ValueError, match="不一致"):
        await binding_service.save_binding(
            db, platform, _state(), binding_id=updated.id, account_id="1002"
        )
    with pytest.raises(ValueError, match="已绑定"):
        await binding_service.save_binding(db, platform, _state(), account_id="1002")
    assert len(await binding_service.list_bindings(db)) == 2


async def test_binding_state_injected_by_domain_and_overrides_manual_globals(db):
    await global_variable_service.create_global_variable(
        db,
        GlobalVariableCreate(
            name="sessionid",
            value="manual-old",
            type="cookie",
            domain="douyin.com",
        ),
    )
    await db.commit()
    platform = binding_service.PLATFORMS["douyin_creator"]
    binding = await binding_service.save_binding(db, platform, _state())
    _, _, storage, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://creator.douyin.com/creator-micro/home"
    )
    by_name = {c["name"]: c for c in cookies}
    assert by_name["sessionid"]["value"] == "bound-secret"
    assert storage["token"] == "bound-token"
    # 无关站点不注入
    _, _, other_storage, other_cookies = (
        await global_variable_service.get_active_globals_grouped(
            db, "https://www.example.com/"
        )
    )
    assert all(c["name"] != "sessionid" for c in other_cookies)
    assert "token" not in other_storage
    # 停用后不注入
    await binding_service.update_binding_enabled(db, binding, False)
    _, _, storage, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://creator.douyin.com/"
    )
    assert all(c.get("value") != "bound-secret" for c in cookies)
    assert "token" not in storage


@pytest.mark.parametrize("legacy_probe_columns", [True, False])
async def test_existing_single_account_schema_migrates_without_renumbering(tmp_path, monkeypatch, legacy_probe_columns):
    from app import database

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", engine)
    try:
        legacy_ddl = str(CreateTable(AccountBinding.__table__).compile(engine.sync_engine))
        removed_columns = (
            ("account_id ", "account_name ", "session_started_at ", "last_probe_at ", "probe_enabled ")
            if not legacy_probe_columns
            else ("account_id ", "account_name ", "session_started_at ")
        )
        legacy_ddl = "\n".join(
            line for line in legacy_ddl.splitlines()
            if not line.lstrip().startswith(removed_columns)
        ).replace(
            "uq_account_bindings_platform_account UNIQUE (platform, account_id)",
            "uq_account_bindings_platform UNIQUE (platform)",
        )
        async with engine.begin() as conn:
            await conn.execute(text(legacy_ddl))
            if legacy_probe_columns:
                await conn.execute(text("""
                    INSERT INTO account_bindings (
                        id, platform, platform_name, domain, storage_state,
                        cookie_count, storage_count, enabled, probe_enabled,
                        last_probe_status, last_probe_error, created_at, updated_at
                    ) VALUES (
                        42, 'douyin_creator', '旧账号', 'creator.douyin.com', '{"cookies": []}',
                        0, 0, 1, 0, '', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                    )
                """))
            else:
                await conn.execute(text("""
                    INSERT INTO account_bindings (
                        id, platform, platform_name, domain, storage_state,
                        cookie_count, storage_count, enabled, last_probe_status,
                        last_probe_error, created_at, updated_at
                    ) VALUES (
                        42, 'douyin_creator', '旧账号', 'creator.douyin.com', '{"cookies": []}',
                        0, 0, 1, '', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                    )
                """))
        await database.init_db()
        await database.init_db()
        async with maker() as db:
            old = await binding_service.get_binding(db, 42)
            assert old.account_id is None
            assert old.probe_enabled is not legacy_probe_columns
            assert old.storage_state == {"cookies": []}
            assert old.session_started_at == old.created_at
            await binding_service.save_binding(
                db, binding_service.PLATFORMS["douyin_creator"], _state(), account_id="new"
            )
            assert [row.id for row in await binding_service.list_bindings(db)] == [42, 43]
    finally:
        await engine.dispose()


def test_login_cookie_detection():
    platform = binding_service.PLATFORMS["douyin_creator"]
    assert binding_service._login_cookie_present(
        [{"name": "sessionid", "value": "v", "domain": ".douyin.com"}], platform
    )
    assert not binding_service._login_cookie_present(
        [{"name": "sessionid", "value": "", "domain": ".douyin.com"}], platform
    )
    assert not binding_service._login_cookie_present(
        [{"name": "sessionid", "value": "v", "domain": "evil.com"}], platform
    )
    assert not binding_service._login_cookie_present(
        [{"name": "DedeUserID", "value": "1001", "domain": ".bilibili.com"}],
        binding_service.PLATFORMS["bilibili_creator"],
    )
    assert not binding_service._on_account_page(
        "https://creator.xiaohongshu.com/login?next=home",
        binding_service.PLATFORMS["xiaohongshu_creator"],
    )


@pytest.fixture
def api_client(db_engine, monkeypatch):
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(binding_service, "AsyncSessionLocal", maker)

    async def override_db():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    yield transport, maker
    app.dependency_overrides.pop(get_db, None)


async def test_http_contract_never_returns_storage_state(api_client, monkeypatch):
    transport, maker = api_client
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        platforms = await client.get("/api/account-bindings/platforms")
        assert platforms.status_code == 200
        assert any(p["key"] == "douyin_creator" for p in platforms.json())

        async def fake_start(platform_key, binding_id=None):
            if platform_key not in binding_service.PLATFORMS:
                raise ValueError("不支持的媒体平台")
            session = binding_service.BindingSession(
                id=99,
                platform=binding_service.PLATFORMS[platform_key],
                frame_file=__import__("pathlib").Path("/tmp/nonexistent.jpg"),
            )
            session._storage_state = _state()
            session.status = "confirming"
            monkeypatch.setitem(binding_service._sessions, 99, session)
            return session

        monkeypatch.setattr(binding_service, "start_binding_session", fake_start)
        started = await client.post(
            "/api/account-bindings/binding-sessions",
            json={"platform": "douyin_creator"},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "confirming"
        path = "/api/account-bindings/binding-sessions/99/confirm"
        assert (await client.post(path, json={})).status_code == 400
        assert (await client.post(path, json={"account_id": "sample-id"})).status_code == 400
        assert (await client.post(path, json={"account_name": "测试账号"})).status_code == 400
        confirmed = await client.post(path, json={"account_id": "sample-id", "account_name": "测试账号"})
        assert confirmed.status_code == 200
        body = confirmed.json()
        assert body["status"] == "success" and body["binding"]["cookie_count"] == 1
        assert body["binding"]["account_name"] == "测试账号"
        assert body["binding"]["account_id"] == "sample-id"
        repeated = await client.post(path, json={"account_name": "测试账号"})
        assert repeated.json()["binding"]["id"] == body["binding"]["id"]
        assert "bound-secret" not in confirmed.text
        assert "bound-secret" not in started.text
        listed = await client.get("/api/account-bindings")
        assert listed.status_code == 200
        assert "bound-secret" not in listed.text
        binding_id = listed.json()[0]["id"]
        disabled = await client.put(
            f"/api/account-bindings/{binding_id}", json={"enabled": False}
        )
        assert disabled.status_code == 200 and disabled.json()["enabled"] is False
        assert (await client.delete(f"/api/account-bindings/{binding_id}")).status_code == 204
        assert (await client.get("/api/account-bindings")).json() == []

        bad = await client.post(
            "/api/account-bindings/binding-sessions", json={"platform": "unknown"}
        )
        assert bad.status_code == 400


@pytest.mark.parametrize("account_name", ["示例创作者", ""])
async def test_binding_reads_current_account_response_from_browser(db_engine, monkeypatch, account_name):
    """通过真正的 Chromium 加载隔离响应，验证自动落库和不完整资料的确认流程。"""
    from app.engine.browser import BrowserOptions

    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(binding_service, "AsyncSessionLocal", maker)
    monkeypatch.setattr(binding_service, "get_browser_options", AsyncMock(return_value=BrowserOptions()))
    host = "creator.example.test"
    platform = "xiaohongshu_creator"
    monkeypatch.setitem(binding_service.PLATFORMS, platform, replace(
        binding_service.PLATFORMS[platform], domain=host, login_url=f"https://{host}/login"
    ))
    monkeypatch.setitem(PROFILE_ENDPOINTS, platform, replace(PROFILE_ENDPOINTS[platform], host=host))
    create_context = binding_service.create_browser_context

    async def handle(route):
        path = urlsplit(route.request.url).path
        if path == "/login":
            await route.fulfill(
                content_type="text/html",
                headers={"set-cookie": "access-token-creator.xiaohongshu.com=scan-ok; Path=/; Secure; HttpOnly"},
                body="""<script>
                    history.replaceState(null, '', '/creator/home')
                    fetch('/api/galaxy/other/info')
                    fetch('/api/galaxy/user/info')
                </script>""",
            )
        elif path == "/api/galaxy/other/info":
            await route.fulfill(json={
                "success": True, "data": {"userId": "other-id", "userName": "别人的账号"},
            })
        elif path == "/api/galaxy/user/info":
            await route.fulfill(json={
                "success": True,
                "data": {"userId": "1001", "userName": account_name, "privateField": "unused"},
            })
        else:
            await route.abort()

    async def mock_context(*args, **kwargs):
        context = await create_context(*args, **kwargs)
        await context.route("**/*", handle)
        return context

    monkeypatch.setattr(binding_service, "create_browser_context", mock_context)
    session = await binding_service.start_binding_session(platform)
    try:
        async with asyncio.timeout(12):
            while session.status == "waiting":
                await asyncio.sleep(0.1)
        assert session.profile == AccountProfile("1001", account_name), session.error
        if not account_name:
            assert session.status == "confirming"
            async with maker() as db:
                assert await binding_service.list_bindings(db) == []
            with pytest.raises(ValueError, match="不一致"):
                await binding_service.confirm_binding_session(session, "other-id", "补填名称")
            await binding_service.confirm_binding_session(session, None, "补填名称")
        await asyncio.wait_for(session._task, timeout=5)
        assert session.status == "success", session.error
        async with maker() as db:
            row, = await binding_service.list_bindings(db)
            assert row.account_id == "1001"
            assert row.account_name == (account_name or "补填名称")
            assert row.storage_state["cookies"][0]["value"] == "scan-ok"
            assert "unused" not in str(row.storage_state)
    finally:
        await binding_service.cancel_session(session)
        binding_service._sessions.pop(session.id, None)


@pytest.mark.parametrize(
    ("platform", "payload", "account_id"),
    [
        ("douyin_creator", {"status_code": 0, "user": {"uid": "123", "nickname": "示例"}}, "123"),
        ("douyin", {"status_code": 0, "user": {"uid": 9007199254740993, "nickname": "示例"}}, "9007199254740993"),
        ("bilibili_creator", {"code": 0, "data": {"isLogin": True, "mid": 123, "uname": "示例"}}, "123"),
        ("weixin_channels", {"errCode": 0, "data": {"finderUser": {"finderUsername": "example@finder", "nickname": "示例"}}}, "example@finder"),
    ],
)
def test_account_response_formats(platform, payload, account_id):
    assert PROFILE_ENDPOINTS[platform].read(payload) == AccountProfile(account_id, "示例")


def test_account_response_ignores_guest_or_invalid_payload():
    endpoint = PROFILE_ENDPOINTS["bilibili_creator"]
    assert not endpoint.read({"code": 0, "data": {"isLogin": False, "mid": 123, "uname": "示例"}}).complete
    assert not endpoint.read({"code": False, "data": {"isLogin": True, "mid": 123, "uname": "示例"}}).complete
    assert not endpoint.read({"code": 0, "data": []}).complete


async def test_send_input_clicks_and_types_on_binding_page(db_engine, monkeypatch):
    """内置浏览器交互：点击与输入转发到页面，坐标按 viewport 计算。"""
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(binding_service, "AsyncSessionLocal", maker)
    monkeypatch.setattr(
        binding_service,
        "get_browser_options",
        AsyncMock(
            return_value=__import__(
                "app.engine.browser", fromlist=["BrowserOptions"]
            ).BrowserOptions()
        ),
    )
    html = (
        b"<html><body style='margin:0'>"
        b"<button id=b style='position:absolute;left:10px;top:10px;width:120px;height:40px'"
        b" onclick=\"document.title='clicked'\">ok</button>"
        b"<input id=i style='position:absolute;left:10px;top:80px;width:200px;height:30px'>"
        b"</body></html>"
    )

    async def handle(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: "
                + str(len(html)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + html
            )
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    platform = binding_service.BindPlatform(
        key="input_test",
        name="交互测试",
        domain="127.0.0.1",
        login_url=f"http://127.0.0.1:{port}/",
        success_cookies=("never_set",),
    )
    monkeypatch.setitem(binding_service.PLATFORMS, "input_test", platform)
    session = None
    try:
        session = await binding_service.start_binding_session("input_test")
        for _ in range(100):
            if session._page is not None and not session._page.is_closed():
                break
            await asyncio.sleep(0.05)
        assert session.viewport_width == 1280
        await session._page.locator("#b").wait_for()
        # 点击按钮（页面坐标）
        await binding_service.send_input(session, {"type": "click", "x": 50, "y": 25})
        assert await session._page.title() == "clicked"
        # 点击输入框并键入文字
        await binding_service.send_input(session, {"type": "click", "x": 60, "y": 95})
        await binding_service.send_input(session, {"type": "type", "text": "abc"})
        assert await session._page.input_value("#i") == "abc"
        # 拖拽：按下/移动/抬起
        await binding_service.send_input(session, {"type": "down", "x": 50, "y": 25})
        await binding_service.send_input(session, {"type": "move", "x": 80, "y": 30, "steps": 3})
        await binding_service.send_input(session, {"type": "up"})
        with pytest.raises(ValueError):
            await binding_service.send_input(session, {"type": "unknown"})
    finally:
        if session is not None:
            await binding_service.cancel_session(session)
            binding_service._sessions.pop(session.id, None)
        server.close()
        await server.wait_closed()


async def test_probe_settings_default_and_bounds(db):
    enabled, interval = await binding_service.get_probe_setting(db)
    assert enabled is True and interval == 300
    enabled, interval = await binding_service.update_probe_setting(
        db, enabled=False, interval_seconds=600
    )
    assert enabled is False and interval == 600
    with pytest.raises(ValueError):
        await binding_service.update_probe_setting(db, interval_seconds=5)
    # 未传字段保留
    enabled, interval = await binding_service.update_probe_setting(db, enabled=True)
    assert enabled is True and interval == 600


@pytest.mark.parametrize("protected_page", [False, True])
async def test_probe_detects_valid_login_and_refreshes_cookie(db_engine, monkeypatch, protected_page):
    """专用探测页能确认账号，登录页会将有效会话误判为失效。"""
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(binding_service, "AsyncSessionLocal", maker)
    monkeypatch.setattr(
        binding_service,
        "get_browser_options",
        AsyncMock(
            return_value=__import__(
                "app.engine.browser", fromlist=["BrowserOptions"]
            ).BrowserOptions()
        ),
    )

    visited = []

    class ProbeProfileCapture:
        def __init__(self, context, platform_key):
            self.context = context
            self.profile = AccountProfile()

        async def wait(self, timeout):
            cookies = await self.context.cookies()
            if visited[-1] == "/platform/post/list" and cookies:
                self.profile = AccountProfile("test-account", "示例")

    monkeypatch.setattr(binding_service, "AccountProfileCapture", ProbeProfileCapture)

    async def handle(reader, writer):
        try:
            request = await reader.readuntil(b"\r\n\r\n")
            path = request.split(b" ", 2)[1].decode()
            if path != "/favicon.ico":
                visited.append(path)
            if path == "/platform/post/list" and b"sessionid=alive" not in request:
                writer.write(b"HTTP/1.1 302 Found\r\nLocation: /login.html\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            else:
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    platform = binding_service.BindPlatform(
        key="probe_test",
        name="探针测试",
        domain="127.0.0.1",
        login_url=f"http://127.0.0.1:{port}" + ("/login.html" if protected_page else "/"),
        probe_url=f"http://127.0.0.1:{port}/platform/post/list" if protected_page else None,
        success_cookies=("sessionid",),
    )
    monkeypatch.setitem(binding_service.PLATFORMS, "probe_test", platform)
    try:
        async with maker() as db:
            saved = await binding_service.save_binding(
                db,
                platform,
                {
                    "cookies": [
                        {
                            "name": "sessionid",
                            "value": "alive",
                            "domain": "127.0.0.1",
                            "path": "/",
                        }
                    ],
                    "origins": [],
                },
                account_id="test-account",
            )
            binding_id = saved.id
            session_started_at = saved.session_started_at
        result = await binding_service.probe_binding(binding_id)
        assert result is not None
        assert result.last_probe_status == "ok"
        assert result.last_probe_at is not None
        assert result.session_started_at == session_started_at
        assert result.storage_state["cookies"][0]["value"] == "alive"
        assert visited == (["/platform/post/list"] if protected_page else ["/"])

        # 登录态缺失 -> invalid
        async with maker() as db:
            b = await db.get(type(result), binding_id)
            b.storage_state = {"cookies": [], "origins": []}
            await db.commit()
        result = await binding_service.probe_binding(binding_id)
        assert result.last_probe_status == "invalid"
        assert "失效" in result.last_probe_error

        # 到期探测：单绑定关闭探针后不参与
        async with maker() as db:
            b = await db.get(type(result), binding_id)
            await binding_service.set_binding_probe_enabled(db, b, False)
        assert await binding_service.run_due_probes() == []
    finally:
        server.close()
        await server.wait_closed()


async def test_http_probe_endpoints(api_client, monkeypatch):
    transport, maker = api_client
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/account-bindings/probe-settings")
        assert res.status_code == 200
        assert res.json() == {"enabled": True, "interval_seconds": 300}
        res = await client.put(
            "/api/account-bindings/probe-settings",
            json={"interval_seconds": 120},
        )
        assert res.status_code == 200 and res.json()["interval_seconds"] == 120
        bad = await client.put(
            "/api/account-bindings/probe-settings", json={"interval_seconds": 1}
        )
        assert bad.status_code == 400


async def test_script_binding_ids_select_specific_account_binding(db):
    from app.schemas.global_variable import GlobalVariableCreate
    from app.services import global_variable_service, script_service
    from app.schemas.script import ScriptCreate
    from app.schemas.workspace import WorkspaceCreate
    from app.services import workspace_service

    ws = await workspace_service.create_workspace(db, WorkspaceCreate(name="绑定测试空间"))
    douyin = binding_service.PLATFORMS["douyin_creator"]
    await binding_service.save_binding(
        db,
        douyin,
        {
            "cookies": [
                {"name": "sessionid", "value": "dy", "domain": ".douyin.com", "path": "/"}
            ],
            "origins": [],
        },
    )
    bilibili = binding_service.PLATFORMS["bilibili_creator"]
    await binding_service.save_binding(
        db,
        bilibili,
        {
            "cookies": [
                {"name": "SESSDATA", "value": "bili", "domain": ".bilibili.com", "path": "/"}
            ],
            "origins": [],
        },
    )
    await global_variable_service.create_global_variable(
        db,
        GlobalVariableCreate(
            name="Authorization", value="header-token", type="header", domain="douyin.com"
        ),
    )
    bindings = await binding_service.list_bindings(db)
    by_platform = {b.platform: b for b in bindings}

    # 留空：按域名自动匹配（只注入 douyin 绑定）
    base = await script_service.create_script(
        db,
        ScriptCreate(
            workspace_id=ws.id,
            name="auto",
            start_url="https://creator.douyin.com/",
            code="pass",
        ),
    )
    assert base.binding_ids == []
    second = await binding_service.save_binding(
        db, douyin,
        {"cookies": [{"name": "sessionid", "value": "another", "domain": ".douyin.com", "path": "/"}]},
        account_id="2002",
    )
    _, _, _, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://creator.douyin.com/", binding_ids=base.binding_ids or None
    )
    assert [c["value"] for c in cookies] == ["dy"]
    _, _, _, cookies = await global_variable_service.get_active_globals_grouped(
        db, base.start_url, binding_ids=[second.id]
    )
    assert [c["value"] for c in cookies] == ["another"]
    with pytest.raises(ValueError, match="同一平台"):
        await script_service.create_script(
            db,
            ScriptCreate(
                workspace_id=ws.id, name="duplicate-platform", code="pass",
                binding_ids=[by_platform["douyin_creator"].id, second.id],
            ),
        )

    # 指定绑定：只使用所选账号，不再按域名匹配；全局 header 仍生效
    selected = await script_service.create_script(
        db,
        ScriptCreate(
            workspace_id=ws.id,
            name="selected",
            start_url="https://creator.douyin.com/",
            code="pass",
            binding_ids=[by_platform["bilibili_creator"].id],
        ),
    )
    headers, _, _, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://creator.douyin.com/", binding_ids=selected.binding_ids
    )
    assert headers == {"Authorization": "header-token"}
    assert [c["value"] for c in cookies] == ["bili"]

    # 指定 douyin 绑定 + 任意起始域名：也能注入
    selected2 = await script_service.create_script(
        db,
        ScriptCreate(
            workspace_id=ws.id,
            name="selected2",
            start_url="https://example.com/",
            code="pass",
            binding_ids=[by_platform["douyin_creator"].id],
        ),
    )
    _, _, _, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://example.com/", binding_ids=selected2.binding_ids
    )
    assert [c["value"] for c in cookies] == ["dy"]

    # 不存在的绑定 ID 校验失败
    with pytest.raises(ValueError, match="账号绑定不存在"):
        await script_service.create_script(
            db,
            ScriptCreate(
                workspace_id=ws.id,
                name="bad",
                start_url="https://creator.douyin.com/",
                code="pass",
                binding_ids=[99999],
            ),
        )

    # 停用绑定后即使指定也不注入
    await binding_service.update_binding_enabled(
        db, by_platform["bilibili_creator"], False
    )
    _, _, _, cookies = await global_variable_service.get_active_globals_grouped(
        db, "https://creator.douyin.com/", binding_ids=selected.binding_ids
    )
    assert cookies == []


async def test_job_snapshot_carries_binding_ids(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from unittest.mock import AsyncMock
    from app.models.script import Script
    from app.services import script_run_service

    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as db:
        script = Script(
            workspace_id=1,
            name="snap",
            code="print(1)",
            start_url="https://creator.douyin.com/",
            inherit_global=True,
            binding_ids=[7],
            inputs=[],
            outputs=[],
        )
        db.add(script)
        await db.commit()
        snapshot = {
            k: getattr(script, k)
            for k in (
                "workspace_id", "name", "description", "start_url", "code",
                "outputs", "inherit_global", "binding_ids", "run_mode",
            )
        }
    assert snapshot["binding_ids"] == [7]
