"""浏览器代理配置：CRUD、密码不回传、轮询/随机策略与 Playwright proxy 参数转化。"""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import database
from app.database import get_db
from app.engine.browser import BrowserOptions, create_browser_context, playwright_proxy_config
from app.main import app
from app.schemas.browser_proxy import BrowserProxyCreate, BrowserProxyUpdate
from app.services import browser_proxy_service as service
from app.services import browser_setting_service


async def _add(db, name, host, port=8080, **kw):
    return await service.create_proxy(
        db,
        BrowserProxyCreate(name=name, host=host, port=port, **kw),
    )


def test_playwright_proxy_config_parses_auth():
    assert playwright_proxy_config(None) is None
    assert playwright_proxy_config("http://proxy.test:3128") == {
        "server": "http://proxy.test:3128"
    }
    assert playwright_proxy_config(
        "socks5://user%40x:p%3Ass@10.0.0.1:1080"
    ) == {
        "server": "socks5://10.0.0.1:1080",
        "username": "user@x",
        "password": "p:ss",
    }
    with pytest.raises(Exception):
        playwright_proxy_config("ftp://bad")


async def test_crud_masks_password_and_validates(db):
    created = await _add(
        db, " 代理A ", "proxy.example.com", 3128,
        protocol="socks5", username="u", password="secret-pass", remark="r",
    )
    assert created.name == "代理A"
    assert created.has_password and created.password == "secret-pass"
    out = service.proxy_to_url(created)
    assert out == "socks5://u:secret-pass@proxy.example.com:3128"

    # 部分更新：未传 password 保留原密码
    updated = await service.update_proxy(
        db, created, BrowserProxyUpdate(enabled=False, remark="changed")
    )
    assert updated.enabled is False and updated.password == "secret-pass"
    assert updated.remark == "changed"

    # 传空字符串清空密码
    cleared = await service.update_proxy(db, created, BrowserProxyUpdate(password=""))
    assert cleared.password == "" and not cleared.has_password
    assert service.proxy_to_url(cleared) == "socks5://u@proxy.example.com:3128"

    with pytest.raises(ValueError, match="主机"):
        await _add(db, "bad", "http://proxy.example.com")
    with pytest.raises(ValueError, match="名称"):
        await _add(db, "  ", "proxy.example.com")
    with pytest.raises(ValueError, match="视口"):
        await _add(db, "bad-viewport", "proxy.example.com", viewport_width=0)
    with pytest.raises(ValueError, match="时区"):
        await _add(db, "bad-timezone", "proxy.example.com", timezone="Mars/Olympus")

    await service.delete_proxy(db, created)
    assert await service.list_proxies(db) == []


async def test_round_robin_and_random_strategies(db):
    for i in range(3):
        await _add(db, f"p{i}", f"host{i}.test", 1000 + i)

    # 默认策略：轮询，依次循环
    assert await service.get_setting(db) == service.ProxySetting(
        enabled=True, strategy="round_robin"
    )
    picked = [await service.pick_proxy_url(db) for _ in range(4)]
    assert picked == [
        "http://host0.test:1000",
        "http://host1.test:1001",
        "http://host2.test:1002",
        "http://host0.test:1000",
    ]

    # 停用其中一个后跳过（游标继续递增，从当前指针位置开始）
    proxies = await service.list_proxies(db)
    await service.update_proxy(db, proxies[1], BrowserProxyUpdate(enabled=False))
    picked = [await service.pick_proxy_url(db) for _ in range(4)]
    assert set(picked[:2]) == {"http://host0.test:1000", "http://host2.test:1002"}
    assert picked[0] == picked[2] and picked[1] == picked[3]
    assert picked[0] != picked[1]

    # 随机策略：结果只来自启用代理
    await service.update_setting(db, strategy="random")
    for _ in range(20):
        assert await service.pick_proxy_url(db) in {
            "http://host0.test:1000",
            "http://host2.test:1002",
        }

    # 关闭代理：返回 None（直连），状态查询不消耗轮询游标
    await service.update_setting(db, enabled=False)
    assert await service.pick_proxy_url(db) is None
    assert (await service.setting_summary(db))["enabled_count"] == 2

    # 无启用代理时返回 None
    await service.update_setting(db, enabled=True, strategy="round_robin")
    for p in await service.list_proxies(db):
        await service.update_proxy(db, p, BrowserProxyUpdate(enabled=False))
    assert await service.pick_proxy_url(db) is None

    with pytest.raises(ValueError):
        await service.update_setting(db, strategy="bad")  # type: ignore[arg-type]


async def test_browser_options_use_picked_proxy_and_status_probe_no_cursor(
    db, db_engine, monkeypatch
):
    await _add(
        db,
        "a",
        "a.test",
        8000,
        user_agent="Mozilla/5.0 Test Chrome",
        accept_language="zh-CN,zh;q=0.9",
        locale="zh-CN",
        timezone="Asia/Shanghai",
        viewport_width=1440,
        viewport_height=900,
        screen_width=1728,
        screen_height=1117,
        device_scale_factor=2,
        navigator_platform="MacIntel",
        hardware_concurrency=8,
        device_memory=8,
    )
    await _add(db, "b", "b.test", 8001)
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(browser_setting_service, "AsyncSessionLocal", maker)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        status = await client.get("/api/mcp/status")
        assert status.json()["browser"]["engine"] == "playwright"
        assert (await client.get("/api/mcp/browser-settings")).status_code == 404

    # 每次实际启动浏览器前取一个：轮询
    async with maker() as other:
        first = await browser_setting_service.get_browser_options()
    async with maker() as other:
        second = await browser_setting_service.get_browser_options()
    assert first.proxy_url == "http://a.test:8000"
    assert second.proxy_url == "http://b.test:8001"
    assert first.user_agent == "Mozilla/5.0 Test Chrome"
    assert first.locale == "zh-CN" and first.timezone == "Asia/Shanghai"
    assert first.viewport_width == 1440 and first.device_scale_factor == 2
    assert second.user_agent is None and second.viewport_width == 1440
    # 子进程通过显式环境变量拿到代理配置
    child = first.to_subprocess_env()["ATP_BROWSER_OPTIONS"]
    assert "http://a.test:8000" in child
    assert "Mozilla/5.0 Test Chrome" in child and "Asia/Shanghai" in child


async def test_direct_client_keeps_identity_and_saved_proxy(db, db_engine, monkeypatch):
    direct = await _add(
        db, "direct", "stored.test", proxy_enabled=False, window_mode="headed",
        username="user", password="secret", user_agent="Direct Client",
    )
    await _add(db, "proxied", "active.test")
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(browser_setting_service, "AsyncSessionLocal", maker)
    options = await browser_setting_service.get_browser_options()
    assert options.proxy_url is None
    assert options.window_mode == "headed"
    assert options.user_agent == "Direct Client"
    child_options = json.loads(options.to_subprocess_env()["ATP_BROWSER_OPTIONS"])
    assert child_options["proxy_url"] is None
    assert child_options["window_mode"] == "headed"
    assert child_options["user_agent"] == "Direct Client"
    assert (await browser_setting_service.get_browser_options()).proxy_url == (
        "http://active.test:8080"
    )

    await service.update_proxy(db, direct, BrowserProxyUpdate(proxy_enabled=True))
    assert (await browser_setting_service.get_browser_options()).proxy_url == (
        "http://user:secret@stored.test:8080"
    )


async def test_existing_clients_keep_network_proxy_after_migration(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    monkeypatch.setattr(database, "engine", engine)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await database.init_db()
        async with maker() as session:
            proxy = await _add(session, "legacy", "legacy.test", enabled=False)
        async with engine.begin() as conn:
            await conn.execute(text("ALTER TABLE browser_proxies DROP COLUMN proxy_enabled"))
            await conn.execute(text("ALTER TABLE browser_proxies DROP COLUMN window_mode"))

        await database.init_db()
        await database.init_db()
        async with maker() as session:
            restored = await service.get_proxy(session, proxy.id)
            assert restored.proxy_enabled is True
            assert restored.window_mode == "default"
            assert restored.enabled is False
            assert restored.host == "legacy.test"
    finally:
        await engine.dispose()


async def test_browser_identity_is_applied_without_overriding_global_header():
    options = BrowserOptions(
        user_agent="Mozilla/5.0 Custom",
        accept_language="en-US,en;q=0.9",
        locale="en-US",
        timezone="America/New_York",
        viewport_width=1366,
        viewport_height=768,
        screen_width=1920,
        screen_height=1080,
        device_scale_factor=1.5,
        is_mobile=False,
        has_touch=False,
        navigator_platform="Win32",
        hardware_concurrency=12,
        device_memory=16,
    )
    context = AsyncMock()
    browser = AsyncMock()
    browser.new_context.return_value = context
    actual = await create_browser_context(
        browser, options, extra_http_headers={"accept-language": "ja-JP"}
    )
    assert actual is context
    kwargs = browser.new_context.call_args.kwargs
    assert kwargs["user_agent"] == "Mozilla/5.0 Custom"
    assert kwargs["locale"] == "en-US"
    assert kwargs["timezone_id"] == "America/New_York"
    assert kwargs["viewport"] == {"width": 1366, "height": 768}
    assert kwargs["screen"] == {"width": 1920, "height": 1080}
    assert kwargs["device_scale_factor"] == 1.5
    assert kwargs["extra_http_headers"] == {"accept-language": "ja-JP"}
    script = context.add_init_script.call_args.args[0]
    assert "Win32" in script and "hardwareConcurrency" in script


async def test_proxy_url_not_exposed_in_public_status():
    from app.engine.browser import BrowserOptions

    status = BrowserOptions(proxy_url="http://u:secret@proxy.test:8080").public_status()
    assert "secret" not in str(status) and "proxy.test" not in str(status)
    assert status["proxy_configured"] is True


@pytest.fixture
def api_client(db_engine):
    maker = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_db():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=app)
    yield transport
    app.dependency_overrides.pop(get_db, None)


async def test_http_contract_masks_password(api_client):
    transport = api_client
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        created = await client.post(
            "/api/browser-proxies",
            json={
                "name": "代理1",
                "protocol": "http",
                "host": "127.0.0.1",
                "port": 8888,
                "username": "user",
                "password": "top-secret",
                "user_agent": "Mozilla/5.0 Browser Profile",
                "accept_language": "zh-CN,zh;q=0.9",
                "locale": "zh-CN",
                "timezone": "Asia/Shanghai",
                "viewport_width": 1440,
                "viewport_height": 900,
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["has_password"] is True
        assert body["user_agent"] == "Mozilla/5.0 Browser Profile"
        assert body["timezone"] == "Asia/Shanghai"
        assert "top-secret" not in created.text and "password" not in body
        pid = body["id"]

        listed = await client.get("/api/browser-proxies")
        assert listed.status_code == 200 and "top-secret" not in listed.text
        assert len(listed.json()) == 1

        updated = await client.put(
            f"/api/browser-proxies/{pid}", json={"remark": "备注", "enabled": False}
        )
        assert updated.status_code == 200 and updated.json()["has_password"]
        assert updated.json()["enabled"] is False

        # 设置接口
        res = await client.get("/api/browser-proxies/settings")
        assert res.json() == {
            "enabled": True,
            "strategy": "round_robin",
            "proxy_count": 1,
            "enabled_count": 0,
        }
        res = await client.put(
            "/api/browser-proxies/settings",
            json={"strategy": "random", "enabled": False},
        )
        assert res.status_code == 200
        assert res.json()["strategy"] == "random" and res.json()["enabled"] is False
        bad = await client.put(
            "/api/browser-proxies/settings", json={"strategy": "unknown"}
        )
        assert bad.status_code == 422

        assert (await client.delete(f"/api/browser-proxies/{pid}")).status_code == 204
        assert (await client.get("/api/browser-proxies")).json() == []
        assert (await client.delete(f"/api/browser-proxies/{pid}")).status_code == 404


async def test_http_contract_accepts_direct_client_without_proxy_host(api_client):
    async with httpx.AsyncClient(transport=api_client, base_url="http://test") as client:
        created = await client.post(
            "/api/browser-proxies", json={"name": "直连客户端", "proxy_enabled": False}
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["proxy_enabled"] is False and body["enabled"] is True
        assert body["host"] == ""

        url = f"/api/browser-proxies/{body['id']}"
        invalid = await client.put(url, json={"proxy_enabled": True})
        assert invalid.status_code == 400
        assert (await client.get(url)).json()["proxy_enabled"] is False

        updated = await client.put(
            url, json={"proxy_enabled": True, "host": "proxy.test"}
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["proxy_enabled"] is True

        turned_off = await client.put(url, json={"proxy_enabled": False})
        assert turned_off.status_code == 200, turned_off.text
        assert turned_off.json()["enabled"] is True
        assert turned_off.json()["proxy_enabled"] is False
        assert turned_off.json()["host"] == "proxy.test"

        headed = await client.put(url, json={"window_mode": "headed"})
        assert headed.status_code == 200, headed.text
        assert (await client.get(url)).json()["window_mode"] == "headed"
        invalid_mode = await client.put(url, json={"window_mode": "unknown"})
        assert invalid_mode.status_code == 422
