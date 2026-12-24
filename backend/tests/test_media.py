"""媒体数据中心：定时采集、作品入库、账号统计、看板配置与接口契约。"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.main import app
from app.models.account_binding import AccountBinding
from app.models.execution import Execution
from app.models.media import (
    MediaAccount,
    MediaDashboard,
    MediaScheduleTask,
    MediaWork,
)
from app.services import media_service


# ---------------- 单元测试：cron 与字段归一化 ----------------


def test_cron_next_time_basic_and_weekday():
    base = datetime(2026, 1, 5, 8, 30)  # 周一
    assert media_service.next_cron_time("0 9 * * *", base) == datetime(2026, 1, 5, 9, 0)
    assert media_service.next_cron_time("*/15 * * * *", base) == datetime(2026, 1, 5, 8, 45)
    # 每周日 23:30（0 与 7 等价）
    assert media_service.next_cron_time("30 23 * * 0", base) == datetime(2026, 1, 11, 23, 30)
    assert media_service.next_cron_time("30 23 * * 7", base) == datetime(2026, 1, 11, 23, 30)
    # 每月 1 日 00:05
    assert media_service.next_cron_time("5 0 1 * *", base) == datetime(2026, 2, 1, 0, 5)
    with pytest.raises(media_service.MediaError):
        media_service.next_cron_time("* * *", base)
    with pytest.raises(media_service.MediaError):
        media_service.next_cron_time("61 * * * *", base)
    with pytest.raises(media_service.MediaError):
        media_service.next_cron_time("0 0 30 2 *", base)


def test_normalize_work_item_aliases():
    item = media_service.normalize_work_item(
        {
            "aweme_id": "123",
            "desc": "首行 #话题",
            "create_time": "2026-09-29 12:59:13",
            "play_count": "1,234",
            "digg_count": 5,
            "like_count": 99,
            "media_type": "视频",
            "duration_seconds": 31.8,
            "share_url": "https://example.com/1",
        }
    )
    assert item["work_id"] == "123"
    assert item["title"] == "首行 #话题"
    assert item["play_count"] == 1234
    assert item["digg_count"] == 5
    assert item["publish_at"] == datetime(2026, 9, 29, 12, 59, 13)
    assert item["url"] == "https://example.com/1"
    # 毫秒时间戳
    ts = 1750000000000
    parsed = media_service.normalize_work_item({"id": "x", "create_timestamp": ts})
    assert parsed["publish_at"] is not None and parsed["publish_at"].year >= 2025


# ---------------- HTTP 契约与入库链路 ----------------


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    import app.database as app_database
    import app.main as app_main
    import app.services.script_run_service as script_run_service
    from app.database import Base, get_db

    engine = create_async_engine("sqlite+aiosqlite://")
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _create():
        import app.models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    import asyncio

    asyncio.run(_create())
    monkeypatch.setattr(app_database, "AsyncSessionLocal", maker)
    monkeypatch.setattr(media_service, "AsyncSessionLocal", maker)
    monkeypatch.setattr(script_run_service, "AsyncSessionLocal", maker)

    async def override_db():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_db

    captured: list[int] = []

    async def fake_enqueue(execution_id):
        captured.append(execution_id)

    monkeypatch.setattr(script_run_service, "enqueue_script_run", fake_enqueue)

    test_client = TestClient(app_main.app)
    test_client.session_maker = maker  # type: ignore[attr-defined]
    test_client.captured = captured  # type: ignore[attr-defined]
    yield test_client
    app.dependency_overrides.pop(get_db, None)
    asyncio.run(engine.dispose())


def _run(coro):
    import asyncio

    return asyncio.run(coro)


def _seed_workspace_script(client, name="抖音作品采集"):
    ws = client.post("/api/workspaces", json={"name": "媒体空间"}).json()
    script = client.post(
        "/api/scripts",
        json={
            "workspace_id": ws["id"],
            "name": name,
            "code": "OUTPUTS['items'] = []",
            "inputs": [
                {"name": "max_pages", "type": "number", "required": False, "default": 3}
            ],
            "outputs": [{"name": "items", "description": "作品列表"}],
        },
    ).json()
    return ws, script


def _seed_binding(client, platform="douyin_creator", account_id="acc-1", account_name="示例账号"):
    async def _create():
        async with client.session_maker() as db:
            row = AccountBinding(
                platform=platform,
                platform_name="抖音创作者平台" if platform == "douyin_creator" else platform,
                account_id=account_id,
                account_name=account_name,
                domain="creator.douyin.com",
                storage_state={"cookies": [], "origins": []},
                enabled=True,
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return row.id

    return _run(_create())


def test_accounts_sync_and_update_from_bindings(client):
    binding_id = _seed_binding(client)
    accounts = client.get("/api/media/accounts").json()
    assert len(accounts) == 1
    account = accounts[0]
    assert account["binding_id"] == binding_id
    assert account["platform"] == "douyin_creator"
    assert account["account_name"] == "示例账号"
    updated = client.put(
        f"/api/media/accounts/{account['id']}",
        json={"follower_count": 1200, "bio": "记录生活"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["follower_count"] == 1200
    assert updated.json()["bio"] == "记录生活"
    detail = client.get(f"/api/media/accounts/{account['id']}").json()
    assert detail["binding_enabled"] is True


def test_works_ingest_stats_and_dashboard_flow(client):
    binding_id = _seed_binding(client)
    ws, script = _seed_workspace_script(client)
    # 定时任务使用 scripts/binding（账号绑定）
    created = client.post(
        "/api/media/schedules",
        json={
            "workspace_id": ws["id"],
            "name": "每日抖音作品采集",
            "script_id": script["id"],
            "binding_id": binding_id,
            "inputs": {"max_pages": 2},
            "schedule_type": "interval",
            "interval_minutes": 60,
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["platform"] == "douyin_creator"
    assert task["next_run_at"] is not None

    # 手动触发 -> 产生 pending Execution 并记录运行
    triggered = client.post(f"/api/media/schedules/{task['id']}/run")
    assert triggered.status_code == 200, triggered.text
    body = triggered.json()
    assert body["status"] == "pending" and body["execution_id"]
    execution_id = body["execution_id"]
    assert execution_id in client.captured

    # 模拟脚本执行成功并写入作品输出
    async def _finish():
        async with client.session_maker() as db:
            execution = await db.get(Execution, execution_id)
            execution.status = "success"
            execution.finished_at = datetime.now()
            execution.outputs = {
                "account_name": "示例账号",
                "account_total": 3,
                "items": [
                    {
                        "aweme_id": "w1",
                        "title": "作品一",
                        "desc": "作品一 描述",
                        "media_type": "视频",
                        "create_time": "2026-01-01 10:00:00",
                        "play_count": 100,
                        "digg_count": 10,
                        "comment_count": 2,
                        "share_count": 1,
                        "collect_count": 3,
                        "author_id": "acc-1",
                        "author_name": "示例账号",
                    },
                    {
                        "aweme_id": "w2",
                        "title": "作品二",
                        "desc": "作品二 描述",
                        "media_type": "图文",
                        "create_time": "2026-01-02 11:00:00",
                        "play_count": 50,
                        "digg_count": 5,
                        "comment_count": 1,
                        "share_count": 0,
                        "collect_count": 1,
                    },
                ],
            }
            await db.commit()
            result = await media_service.ingest_execution(db, execution, commit=True)
            account = (await db.execute(select(MediaAccount))).scalars().first()
            return account.id, result

    account_id, result = _run(_finish())
    assert result["created"] == 2 and result["updated"] == 0

    # 再次入库：幂等更新，不重复新增
    async def _ingest_again():
        async with client.session_maker() as db:
            execution = await db.get(Execution, execution_id)
            execution.outputs["items"][0]["play_count"] = 200
            await db.commit()
            return await media_service.ingest_execution(db, execution, commit=True)

    again = _run(_ingest_again())
    assert again["created"] == 0 and again["updated"] == 2

    works = client.get("/api/media/works").json()
    assert works["total"] == 2
    assert works["summary"] == {"play_count": 250, "digg_count": 15, "engagement": 23}
    second_page = client.get("/api/media/works", params={"skip": 1, "limit": 1}).json()
    assert len(second_page["items"]) == 1
    assert second_page["summary"] == works["summary"]
    first = next(w for w in works["items"] if w["work_id"] == "w1")
    assert first["play_count"] == 200
    assert first["media_account_id"] == account_id
    filtered = client.get("/api/media/works", params={"keyword": "图文"}).json()
    assert filtered["total"] == 1 and filtered["items"][0]["work_id"] == "w2"
    assert filtered["summary"] == {"play_count": 50, "digg_count": 5, "engagement": 7}
    sorted_works = client.get("/api/media/works", params={"sort": "play_count", "order": "desc"}).json()
    assert [w["work_id"] for w in sorted_works["items"]] == ["w1", "w2"]

    detail = client.get(f"/api/media/works/{first['id']}").json()
    assert detail["work_id"] == "w1" and detail["raw"]["aweme_id"] == "w1"

    account = client.get(f"/api/media/accounts/{account_id}").json()
    assert account["works_count"] == 2
    assert account["total_play_count"] == 250
    assert account["total_digg_count"] == 15
    assert account["total_comment_count"] == 3
    assert account["claimed_works_count"] == 3
    assert account["avg_play_count"] == 125.0

    analytics = client.get("/api/media/analytics", params={"days": 30}).json()
    assert analytics["totals"]["works"] == 2
    assert analytics["totals"]["play_count"] == 250
    assert analytics["totals"]["engagement"] == 15 + 3 + 1 + 4
    assert analytics["platforms"][0]["platform"] == "douyin_creator"
    assert analytics["platforms"][0]["works"] == 2
    assert {t["media_type"] for t in analytics["media_types"]} == {"视频", "图文"}
    assert analytics["top_works"][0]["work_id"] == "w1"
    assert any(w["work_id"] == "w2" for w in analytics["recent_works"])
    assert analytics["schedule"]["total"] == 1 and analytics["schedule"]["enabled"] == 1

    # 平台筛选
    filtered_analytics = client.get("/api/media/analytics", params={"platform": "bilibili_creator"}).json()
    assert filtered_analytics["totals"]["works"] == 0


def test_manual_import_history_execution(client):
    _seed_binding(client)
    ws, script = _seed_workspace_script(client)
    run = client.post(f"/api/scripts/{script['id']}/run", json={"mode": "manual", "inputs": {}})
    execution_id = run.json()["execution_id"]

    async def _finish():
        async with client.session_maker() as db:
            execution = await db.get(Execution, execution_id)
            execution.status = "success"
            execution.finished_at = datetime.now()
            execution.outputs = {
                "items": [
                    {"id": "legacy-1", "title": "历史作品", "view_count": 88, "like_count": 9}
                ]
            }
            await db.commit()

    _run(_finish())
    res = client.post("/api/media/works/import", json={})
    assert res.status_code == 200, res.text
    assert res.json()["works_created"] == 1
    works = client.get("/api/media/works").json()
    assert works["total"] == 1
    assert works["items"][0]["work_id"] == "legacy-1"
    assert works["items"][0]["play_count"] == 88


def test_schedule_validation_cron_toggle_and_runs(client):
    ws, script = _seed_workspace_script(client)
    bad = client.post(
        "/api/media/schedules",
        json={
            "workspace_id": ws["id"],
            "name": "无效 cron",
            "script_id": script["id"],
            "schedule_type": "cron",
            "cron_expr": "bad cron",
        },
    )
    assert bad.status_code == 400
    bad_inputs = client.post(
        "/api/media/schedules",
        json={
            "workspace_id": ws["id"],
            "name": "参数错误",
            "script_id": script["id"],
            "inputs": {"unknown": 1},
        },
    )
    assert bad_inputs.status_code == 400

    created = client.post(
        "/api/media/schedules",
        json={
            "workspace_id": ws["id"],
            "name": "工作日早九点",
            "script_id": script["id"],
            "schedule_type": "cron",
            "cron_expr": "0 9 * * 1-5",
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["next_run_at"].endswith("09:00:00")

    # 到期自动触发：把 next_run_at 调早
    async def _make_due():
        async with client.session_maker() as db:
            row = await db.get(MediaScheduleTask, task["id"])
            row.next_run_at = datetime.now() - timedelta(minutes=1)
            await db.commit()

    _run(_make_due())
    triggered = _run(media_service.run_due_schedules())
    assert len(triggered) == 1
    updated = client.get(f"/api/media/schedules/{task['id']}").json()
    assert updated["last_run_at"] is not None
    assert updated["last_execution_id"] in client.captured
    assert updated["next_run_at"] > datetime.now().isoformat()

    runs = client.get(f"/api/media/schedules/{task['id']}/runs").json()
    assert runs["total"] == 1 and runs["items"][0]["trigger"] == "schedule"
    assert len(client.get("/api/media/runs").json()["items"]) == 1

    # 停用后不入调度
    disabled = client.put(
        f"/api/media/schedules/{task['id']}",
        json={
            "workspace_id": ws["id"],
            "name": "工作日早九点",
            "script_id": script["id"],
            "schedule_type": "cron",
            "cron_expr": "0 9 * * 1-5",
            "enabled": False,
        },
    )
    assert disabled.status_code == 200 and disabled.json()["next_run_at"] is None
    assert _run(media_service.run_due_schedules()) == []

    assert client.delete(f"/api/media/schedules/{task['id']}").status_code == 204
    assert client.get(f"/api/media/schedules/{task['id']}").status_code == 404


def test_schedule_with_deleted_script_records_failure(client):
    ws, script = _seed_workspace_script(client)
    created = client.post(
        "/api/media/schedules",
        json={
            "workspace_id": ws["id"],
            "name": "待删脚本任务",
            "script_id": script["id"],
            "schedule_type": "interval",
            "interval_minutes": 30,
        },
    ).json()

    async def _drop_script():
        async with client.session_maker() as db:
            from app.models.script import Script

            row = await db.get(Script, script["id"])
            await db.delete(row)
            await db.commit()

    _run(_drop_script())
    run = client.post(f"/api/media/schedules/{created['id']}/run").json()
    assert run["status"] == "failed" and "脚本不存在" in run["error"]
    task = client.get(f"/api/media/schedules/{created['id']}").json()
    assert task["last_status"] == "failed" and "脚本不存在" in task["last_error"]


def test_dashboard_crud_default_and_duplicate(client):
    dashboards = client.get("/api/media/dashboards").json()
    assert len(dashboards) == 1 and dashboards[0]["is_default"] is True
    default = dashboards[0]
    assert any(w["type"] == "stat" for w in default["widgets"])
    assert any(w["type"] == "line" for w in default["widgets"])

    custom = client.post(
        "/api/media/dashboards",
        json={
            "name": "我的看板",
            "description": "自定义",
            "widgets": [
                {"id": "c1", "type": "stat", "title": "作品总数", "span": 4, "config": {"metric": "works"}},
                {"id": "c2", "type": "bar", "title": "平台分布", "span": 8, "config": {"dataset": "platforms", "value": "play_count"}},
            ],
        },
    )
    assert custom.status_code == 201, custom.text
    row = custom.json()
    assert row["is_default"] is False and len(row["widgets"]) == 2

    updated = client.put(
        f"/api/media/dashboards/{row['id']}",
        json={
            "name": "我的看板 v2",
            "widgets": [{"id": "c1", "type": "ranking", "title": "TOP", "span": 12, "config": {"limit": 5}}],
        },
    )
    assert updated.status_code == 200 and updated.json()["name"] == "我的看板 v2"

    # 重复组件 ID 拒绝
    bad = client.put(
        f"/api/media/dashboards/{row['id']}",
        json={
            "name": "重复",
            "widgets": [
                {"id": "x", "type": "stat", "span": 3, "config": {}},
                {"id": "x", "type": "stat", "span": 3, "config": {}},
            ],
        },
    )
    assert bad.status_code == 400

    dup = client.post(f"/api/media/dashboards/{row['id']}/duplicate", json={"name": "我的看板 副本"})
    assert dup.status_code == 201 and dup.json()["name"] == "我的看板 副本"

    # 默认看板不可删除
    assert client.delete(f"/api/media/dashboards/{default['id']}").status_code == 400

    switched = client.post(f"/api/media/dashboards/{row['id']}/set-default")
    assert switched.status_code == 200 and switched.json()["is_default"] is True
    assert client.get(f"/api/media/dashboards/{default['id']}").json()["is_default"] is False
    assert client.delete(f"/api/media/dashboards/{default['id']}").status_code == 204
    assert client.get(f"/api/media/dashboards/{row['id']}").json()["is_default"] is True


def test_script_templates_and_create_script(client):
    templates = client.get("/api/media/script-templates").json()
    keys = {t["key"] for t in templates}
    assert {"douyin_creator_works", "generic_works"} <= keys
    ws, _ = _seed_workspace_script(client)
    binding_id = _seed_binding(client)
    created = client.post(
        "/api/media/script-templates/douyin_creator_works/scripts",
        json={"workspace_id": ws["id"], "binding_id": binding_id},
    )
    assert created.status_code == 201, created.text
    script = created.json()
    assert script["binding_ids"] == [binding_id]
    assert "creator.douyin.com" in script["start_url"]

    # 平台不匹配的绑定拒绝
    other_id = _seed_binding(client, platform="bilibili_creator", account_id="bili-1")
    mismatch = client.post(
        "/api/media/script-templates/douyin_creator_works/scripts",
        json={"workspace_id": ws["id"], "binding_id": other_id},
    )
    assert mismatch.status_code == 400


def test_execution_success_auto_ingests_works(client):
    """run_script_execution 成功后自动把作品写入媒体库。"""
    binding_id = _seed_binding(client)
    ws, script = _seed_workspace_script(client)
    async def _seed():
        async with client.session_maker() as db:
            from app.models.script import Script
            row = await db.get(Script, script["id"])
            row.binding_ids = [binding_id]
            await db.commit()
    _run(_seed())
    from app.services import script_run_service
    async def _run_all():
        async with client.session_maker() as db:
            from app.models.script import Script
            script_row = await db.get(Script, script["id"])
            execution = await script_run_service.start_script_execution(
                db, script_row, mode="manual", inputs={}
            )
            return execution.id
    eid = _run(_run_all())
    async def _fake_execute(*args, **kwargs):
        return "logs", {
            "account_name": "示例账号",
            "items": [{"aweme_id": "auto-1", "title": "自动入库作品", "play_count": 12}],
        }
    import app.services.script_run_service as srs
    original = srs.execute_script_code
    async def _patched(script, inputs, execution_id, log_callback, **kwargs):
        return await _fake_execute()
    srs.execute_script_code = _patched
    try:
        async def _finish():
            return await srs.run_script_execution(eid)
        _run(_finish())
    finally:
        srs.execute_script_code = original
    async def _state():
        async with client.session_maker() as db:
            from app.models.media import MediaWork
            return list((await db.execute(select(MediaWork))).scalars())
    rows = _run(_state())
    assert len(rows) == 1 and rows[0].work_id == "auto-1" and rows[0].play_count == 12
    accounts = client.get("/api/media/accounts").json()
    assert accounts[0]["works_count"] == 1
    assert accounts[0]["total_play_count"] == 12


def test_provision_platform_collection_creates_scripts_and_schedules(client):
    """为每个启用绑定创建平台空间、采集脚本与定时任务；登录态失效的平台任务停用。"""
    douyin_id = _seed_binding(client, platform="douyin", account_id="dy-1", account_name="主站账号")
    bili_id = _seed_binding(client, platform="bilibili_creator", account_id="bili-1", account_name="B 站账号")

    async def _mark_bili_invalid():
        async with client.session_maker() as db:
            row = await db.get(AccountBinding, bili_id)
            row.last_probe_status = "invalid"
            await db.commit()

    _run(_mark_bili_invalid())

    res = client.post("/api/media/platform-collection/setup")
    assert res.status_code == 200, res.text
    rows = res.json()
    assert {r["platform"] for r in rows} == {"douyin", "bilibili_creator"}
    douyin = next(r for r in rows if r["platform"] == "douyin")
    bilibili = next(r for r in rows if r["platform"] == "bilibili_creator")

    assert douyin["workspace_name"] == "媒体采集"
    assert douyin["script_created"] is True and douyin["schedule_created"] is True
    assert douyin["schedule_enabled"] is True
    assert bilibili["workspace_id"] == douyin["workspace_id"]
    assert bilibili["schedule_enabled"] is False
    assert "登录态已失效" in bilibili["skipped_reason"]

    script = client.get(f"/api/scripts/{douyin['script_id']}").json()
    assert script["binding_ids"] == [douyin_id]
    assert script["start_url"] == "https://www.douyin.com/user/self"
    task = client.get(f"/api/media/schedules/{douyin['schedule_id']}").json()
    assert task["binding_id"] == douyin_id
    assert task["platform"] == "douyin"
    assert task["next_run_at"] is not None

    # 再次执行幂等：复用脚本与任务
    res2 = client.post("/api/media/platform-collection/setup")
    again = {r["platform"]: r for r in res2.json()}
    assert again["douyin"]["script_id"] == douyin["script_id"]
    assert again["douyin"]["schedule_id"] == douyin["schedule_id"]
    assert again["douyin"]["script_created"] is False
    assert again["douyin"]["schedule_created"] is False


def test_media_migration_merges_spaces_accounts_and_works(client):
    from app.models.script import Script
    from app.models.workspace import Workspace

    binding_id = _seed_binding(client, platform="douyin", account_id="same")
    now = datetime.now()

    async def migrate():
        async with client.session_maker() as db:
            old = Workspace(name="抖音主站采集")
            first = MediaAccount(platform="douyin_creator")
            duplicate = MediaAccount(platform="douyin", binding_id=binding_id)
            db.add_all([old, first, duplicate])
            await db.flush()
            script = Script(name="旧采集脚本", workspace_id=old.id, binding_ids=[binding_id])
            db.add(script)
            await db.flush()
            task = MediaScheduleTask(
                name="旧任务", script_id=script.id, workspace_id=old.id, media_account_id=duplicate.id,
            )
            db.add_all([
                task,
                MediaWork(media_account_id=first.id, platform="douyin_creator", work_id="w1", play_count=12,
                          first_collected_at=now - timedelta(days=1), last_collected_at=now - timedelta(days=1)),
                MediaWork(media_account_id=duplicate.id, platform="douyin", work_id="w1", play_count=20,
                          first_collected_at=now, last_collected_at=now),
                MediaWork(media_account_id=duplicate.id, platform="douyin", work_id="w2", play_count=3),
            ])
            await db.commit()
            old_id, first_id, script_id, task_id = old.id, first.id, script.id, task.id
            await media_service.migrate_media_collection(db)
            await media_service.migrate_media_collection(db)
            assert await db.get(Workspace, old_id) is None
            shared = await db.scalar(select(Workspace).where(Workspace.name == "媒体采集"))
            assert (await db.get(Script, script_id)).workspace_id == shared.id
            task = await db.get(MediaScheduleTask, task_id)
            assert (task.workspace_id, task.media_account_id) == (shared.id, first_id)
            account = (await db.scalars(select(MediaAccount))).one()
            assert (account.binding_id, account.works_count, account.total_play_count) == (binding_id, 2, 23)
            work = await db.scalar(select(MediaWork).where(MediaWork.work_id == "w1"))
            assert work.first_collected_at == now - timedelta(days=1)

    _run(migrate())


def test_incremental_media_ingest_reuses_account_and_preserves_current_values(client):
    first = _seed_binding(client, platform="douyin_creator", account_id="same")
    second = _seed_binding(client, platform="douyin", account_id="same")
    now = datetime.now()

    async def ingest():
        async with client.session_maker() as db:
            async def collect(binding_id, observed_at, items):
                execution = Execution(
                    target_type="script", target_id=1, status="success", finished_at=observed_at,
                    script_snapshot={"binding_ids": [binding_id]}, outputs={"items": items},
                )
                return await media_service.ingest_execution(db, execution)

            await media_service.sync_accounts_from_bindings(db)
            await collect(first, now, [
                {"id": "w1", "title": "标题", "view_count": 5, "likes": 8, "cover_url": "https://images.example/first.jpg"},
                {"id": "w2", "view_count": 6},
            ])
            result = await collect(second, now + timedelta(seconds=1), [
                {"aweme_id": "w1", "play_count": 10},
                {"aweme_id": "w1", "comment_count": 2},
                {"aweme_id": "w3", "play_count": 2},
            ])
            assert (result["created"], result["updated"]) == (1, 1)
            await collect(first, now - timedelta(seconds=1), [{"id": "w1", "play_count": 1}])
            account = (await db.scalars(select(MediaAccount))).one()
            assert account.works_count == 3 and account.total_play_count == 18
            work = await db.scalar(select(MediaWork).where(MediaWork.work_id == "w1"))
            assert (work.title, work.digg_count, work.comment_count) == ("标题", 8, 2)
            assert work.cover_url == "https://images.example/first.jpg"
            await collect(second, now + timedelta(seconds=2), [
                {"id": "w1", "cover": {"url_list": ["https://images.example/updated.jpg"]}},
            ])
            work = await db.scalar(select(MediaWork).where(MediaWork.work_id == "w1"))
            assert work.cover_url == "https://images.example/updated.jpg"
            assert work.first_collected_at == now - timedelta(seconds=1)

    _run(ingest())


def test_weixin_template_waits_for_created_work_list_after_account_response():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from textwrap import indent

    class Page:
        url = "https://channels.weixin.qq.com/platform/post/list"

        def __init__(self):
            self.next_page = AsyncMock()
            self.next_page.click.side_effect = self.click_next
            control = SimpleNamespace(first=self.next_page)
            control.or_ = lambda _: control
            control.filter = lambda **_: control
            self.get_by_role = lambda *args, **kwargs: control
            self.get_by_text = lambda *args, **kwargs: control
            self.get_by_title = lambda *args, **kwargs: control

        def on(self, event, callback):
            assert event == "response"
            self.callback = callback

        async def goto(self, *args, **kwargs):
            self.emit("/cgi-bin/mmfinderassistant-bin/auth/auth_data", {
                "errCode": 0, "data": {"finderUser": {"finderUsername": "fixture"}},
            })

        def emit(self, path, payload):
            self.callback(SimpleNamespace(
                url=f"https://channels.weixin.qq.com{path}",
                ok=True,
                status=201,
                json=AsyncMock(return_value=payload),
            ))

        async def emit_page(self, work_id, more):
            import asyncio

            self.emit("/micro/content/cgi-bin/mmfinderassistant-bin/post/post_list", {
                "errCode": 0,
                "data": {
                    "list": [{"objectId": work_id, "likeCount": 3}],
                    "totalCount": 2,
                    "continueFlag": more,
                },
            })
            await asyncio.sleep(0)

        async def wait_for_timeout(self, milliseconds):
            await self.emit_page("work-1", True)

        async def click_next(self, **kwargs):
            await self.emit_page("work-2", False)

    output = {}
    page = Page()
    env = {
        "page": page, "COLLECT": SimpleNamespace(check=AsyncMock(), before_action=AsyncMock()),
        "INPUTS": {"max_pages": 3}, "OUTPUTS": output,
    }
    code = media_service.SCRIPT_TEMPLATES["weixin_channels_works"]["code"]
    exec("async def collect():\n" + indent(code, "    "), env)
    _run(env["collect"]())
    assert output["account"]["account_id"] == "fixture"
    assert {item["work_id"]: item["digg_count"] for item in output["items"]} == {"work-1": 3, "work-2": 3}
    assert output["account_total"] == 2
    page.next_page.click.assert_awaited_once()



@pytest.mark.parametrize("fields", [
    {"video": {"cover": {"url_list": ["//images.example/cover.jpg"]}}},
    {"pic": "https://images.example/cover.jpg"},
    {"imageList": [{"urlDefault": "https://images.example/cover.jpg"}]},
    {"desc": {"media": [{"url": "https://images.example/video.mp4", "thumbUrl": "https://images.example/cover.jpg"}]}},
    {"modules": [{"module_content": {"paragraphs": [{"pic": {"pics": [{"url": "https://images.example/cover.jpg"}]}}]}}]},
])
def test_media_work_normalization_extracts_platform_cover(fields):
    assert media_service.normalize_work_item({"id": "1", **fields})["cover_url"] == "https://images.example/cover.jpg"
    assert media_service.normalize_work_item({"id": "1", "cover_url": "javascript:alert(1)"})["cover_url"] == ""


def test_media_scan_requires_two_distinct_known_pages_in_order():
    from app.engine.media_scan import MediaScan

    scan = MediaScan({"mode": "incremental", "known_ids": ["a", "b", "c"]}, 10)
    assert not scan.page([("new", "2026-12-24 12:00:00")])
    first = [("a", "2026-12-23 12:00:00")]
    assert not scan.page(first)
    assert not scan.page(first)
    assert scan.page([("b", "2026-12-22 12:00:00")])
    assert scan.result(False) == {"complete": True}

    unsorted = MediaScan({"mode": "incremental", "known_ids": ["a", "b", "c"]}, 10)
    assert not unsorted.page(first)
    assert not unsorted.page([("b", "2026-12-24 12:00:00")])
    assert not unsorted.page([("c", "2026-12-22 12:00:00")])
    assert unsorted.result(False) == {"complete": False}


def test_scheduled_media_checkpoint_survives_partial_run_and_switches_to_deep(client):
    from app.models.script import Script

    binding_id = _seed_binding(client, platform="weixin_channels", account_id="fixture")
    planned = client.post("/api/media/platform-collection/setup").json()[0]

    async def verify():
        async with client.session_maker() as db:
            task = await db.get(MediaScheduleTask, planned["schedule_id"])
            script = await db.get(Script, task.script_id)
            start = datetime.now()
            account = await db.get(MediaAccount, task.media_account_id)
            db.add(MediaWork(
                media_account_id=account.id, platform=task.platform, work_id="known",
                first_collected_at=start - timedelta(days=1),
            ))
            await db.commit()

            options = await media_service._plan_media_scan(db, task, script, {"max_pages": 3}, start)
            assert (options["mode"], options["known_ids"], options["page_limit"]) == ("incremental", ["known"], 3)

            execution = Execution(
                target_id=script.id, target_type="script", status="success",
                finished_at=start + timedelta(seconds=1),
                script_snapshot={"binding_ids": [binding_id], "media_scan": options},
                outputs={"items": [{"work_id": "partial-new"}], "_media_scan": {"complete": False}},
            )
            await media_service.ingest_scheduled_execution(db, execution)

            retry = await media_service._plan_media_scan(db, task, script, {"max_pages": 3}, start + timedelta(hours=6))
            assert retry["cutoff"] == options["cutoff"]
            assert retry["known_ids"] == ["known"]
            assert retry["page_limit"] == 8
            assert task.collection_state["last_complete"] is False

            deep = await media_service._plan_media_scan(db, task, script, {"max_pages": 3}, start + timedelta(days=9))
            assert deep["mode"] == "deep" and deep["known_ids"] == []
            execution.script_snapshot = {"binding_ids": [binding_id], "media_scan": deep}
            execution.finished_at = start + timedelta(days=9, seconds=1)
            execution.outputs = {"items": [{"work_id": "older"}], "_media_scan": {"complete": True}}
            await media_service.ingest_scheduled_execution(db, execution)
            assert task.collection_state["last_mode"] == "deep"
            assert task.collection_state["last_complete"] is True
            assert "deep" not in task.collection_state
            assert task.collection_state["incremental"]["cutoff"] == options["cutoff"]

    _run(verify())


def test_enabling_schedule_keeps_deep_scan_checkpoint_and_displays_next_slot(client):
    binding_id = _seed_binding(client, platform="weixin_channels", account_id="scan-timing")
    planned = client.post("/api/media/platform-collection/setup").json()[0]
    task_id = planned["schedule_id"]
    cutoff = datetime.now() + timedelta(hours=7)

    async def seed_disabled_task():
        async with client.session_maker() as db:
            task = await db.get(MediaScheduleTask, task_id)
            task.enabled = False
            task.next_run_at = None
            task.inputs = {}
            task.collection_state = {"binding_id": binding_id, "deep_after": cutoff.isoformat()}
            await db.commit()

    _run(seed_disabled_task())
    url = f"/api/media/schedules/{task_id}"
    task = client.get(url).json()
    assert task["next_deep_scan_at"] is None
    response = client.put(url, json={**task, "enabled": True})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert datetime.fromisoformat(updated["next_deep_scan_at"]) == (
        datetime.fromisoformat(updated["next_run_at"]) + timedelta(hours=6)
    )
    listed = next(row for row in client.get("/api/media/schedules").json() if row["id"] == task_id)
    assert listed["next_deep_scan_at"] == updated["next_deep_scan_at"]


def test_configurable_media_deep_scan_keeps_regular_schedule(client):
    binding_id = _seed_binding(client, platform="weixin_channels", account_id="deep-config")
    planned = client.post("/api/media/platform-collection/setup").json()[0]
    url = f"/api/media/schedules/{planned['schedule_id']}"
    original = client.get(url).json()
    assert original["deep_scan_interval_days"] == 7
    assert original["next_deep_scan_at"]

    invalid = client.put(url, json={**original, "deep_scan_interval_days": 0})
    assert invalid.status_code == 422
    changed = client.put(url, json={**original, "deep_scan_interval_days": 2})
    assert changed.status_code == 200, changed.text
    updated = changed.json()
    assert updated["next_run_at"] == original["next_run_at"]
    assert updated["next_deep_scan_at"] < original["next_deep_scan_at"]

    response = client.put(url, json={**updated, "deep_scan_enabled": False})
    assert response.status_code == 200
    off = response.json()
    assert off["enabled"] and off["next_run_at"] == original["next_run_at"]
    assert off["next_deep_scan_at"] is None

    async def verify_plan():
        from app.models.script import Script

        async with client.session_maker() as db:
            task = await db.get(MediaScheduleTask, off["id"])
            script = await db.get(Script, task.script_id)
            future = datetime.now() + timedelta(days=3)
            options = await media_service._plan_media_scan(db, task, script, task.inputs, future)
            assert options["mode"] == "incremental"
            task.deep_scan_enabled = True
            assert (await media_service._plan_media_scan(db, task, script, task.inputs, future))["mode"] == "deep"

    _run(verify_plan())


def test_public_douyin_account_without_binding_deduplicates_and_uses_public_identity(client):
    from app.models.script import Script

    _seed_binding(client, platform="douyin", account_id="owner")
    url = "https://www.douyin.com/user/MS4wLjABAAAAtestPublicProfile"
    route = "/api/media/accounts/public/douyin"
    rejected = client.post(route, json={"profile_url": "https://www.douyin.com/user/self"})
    assert rejected.status_code == 400
    response = client.post(route, json={"profile_url": url + "?from=share"})
    assert response.status_code == 201, response.text
    task = response.json()
    again = client.post(route, json={"profile_url": url + "/"}).json()
    assert again["schedule_id"] == task["schedule_id"] and again["execution_id"] == task["execution_id"]

    async def finish():
        async with client.session_maker() as db:
            execution = await db.get(Execution, task["execution_id"])
            account = await db.get(MediaAccount, task["account_id"])
            schedule = await db.get(MediaScheduleTask, task["schedule_id"])
            script = await db.get(Script, schedule.script_id)
            assert not script.inherit_global and script.binding_ids == []
            assert account.binding_id is None and schedule.enabled
            execution.status = "success"
            execution.outputs = {
                "public_profile_url": url, "account": {"account_name": "公开作者"},
                "items": [{"work_id": "public-work", "digg_count": 12}],
            }
            await media_service.ingest_scheduled_execution(db, execution)
            assert account.works_count == 1 and account.account_name == "公开作者"
            execution.outputs = {
                **execution.outputs,
                "account": {"account_id": "public-uid", "account_name": "公开作者"},
                "items": [{"work_id": "public-work", "digg_count": 15, "comment_count": 0}],
            }
            await media_service.ingest_scheduled_execution(db, execution)
            assert account.account_id == "public-uid" and account.works_count == 1
            assert account.total_digg_count == 15 and account.binding_id is None
            assert schedule.media_account_id == account.id
            options = await media_service._plan_media_scan(db, schedule, script, {}, datetime.now())
            assert options["source"] == url and options["known_ids"] == ["public-work"]
            manual_deep = await media_service._plan_media_scan(db, schedule, script, {}, datetime.now(), force_deep=True)
            assert manual_deep["public_deep"] and manual_deep["known_ids"] == []
            from app.engine.media_scan import MediaScan
            assert MediaScan(manual_deep, 10).work_limit == 10_000

    _run(finish())
    response = client.get("/api/media/works", params={"media_account_id": task["account_id"]}).json()
    row = response["items"][0]
    assert row["comment_count"] == 0 and "comment_count" not in row["missing_metrics"]
    assert "share_count" in row["missing_metrics"]


def test_public_douyin_matches_profile_and_collects_only_its_works():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.engine.douyin_public import collect_public_douyin
    from app.engine.media_scan import MediaScan

    target = "MS4wLjABAAAAtestPublicProfile"
    profile_url = f"https://www.douyin.com/user/{target}"

    class PublicPage:
        def on(self, event, callback):
            self.callback = callback

        def remove_listener(self, event, callback):
            assert callback is self.callback

        async def goto(self, url, **kwargs):
            assert url == profile_url
            api = "https://www.douyin.com/aweme/v1/web/"
            for path, payload in (
                ("user/profile/other/", {"user": {"sec_uid": target, "nickname": "公开作者", "follower_count": 20}}),
                ("aweme/post/", {"has_more": 0, "aweme_list": [
                    {"aweme_id": "work-one", "author": {"sec_uid": target}, "statistics": {"digg_count": 2}},
                    {
                        "aweme_id": "work-co-created",
                        "author": {"sec_uid": "other-account"},
                        "cooperation_info": {"co_creators": [{"sec_uid": target}]},
                        "statistics": {"digg_count": 7},
                    },
                    {"aweme_id": "unrelated", "author": {"sec_uid": "other-account"}},
                ]}),
            ):
                self.callback(SimpleNamespace(
                    url=f"{api if path.startswith('user/') else api.replace('www.', 'www-hj.')}{path}?sec_user_id={target}", ok=True,
                    json=AsyncMock(return_value=payload),
                ))
            await asyncio.sleep(0)

    result = _run(collect_public_douyin(
        PublicPage(), SimpleNamespace(check=AsyncMock()), profile_url, MediaScan({}, 1),
    ))
    assert result["public_profile_url"] == profile_url
    assert result["account"]["follower_count"] == 20
    assert [(item["work_id"], item["digg_count"]) for item in result["items"]] == [
        ("work-one", 2), ("work-co-created", 7),
    ]


def test_public_douyin_backfills_missing_stats_from_detail_api():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.engine.douyin_public import collect_public_douyin
    from app.engine.media_scan import MediaScan

    target = "MS4wLjABAAAAtestPublicProfile"
    profile_url = f"https://www.douyin.com/user/{target}"

    class PublicPage:
        url = profile_url

        def on(self, event, callback):
            self.callback = callback

        def remove_listener(self, event, callback):
            assert callback is self.callback

        async def wait_for_timeout(self, ms):
            await asyncio.sleep(0)

        async def evaluate(self, script, work_id):
            assert work_id == "pinned-work"
            return {
                "status": 200, "retryAfter": "",
                "payload": {
                    "status_code": 0,
                    "aweme_detail": {
                        "aweme_id": "pinned-work",
                        "author": {"sec_uid": "co-creator"},
                        "cooperation_info": {"co_creators": [{"sec_uid": target}]},
                        "statistics": {"digg_count": 31, "comment_count": 4},
                    },
                },
            }

        async def goto(self, url, **kwargs):
            assert url == profile_url
            for path, payload in (
                ("user/profile/other/", {"user": {"sec_uid": target, "nickname": "公开作者"}}),
                ("aweme/post/", {"has_more": 0, "aweme_list": [
                    {"aweme_id": "pinned-work", "author": {"sec_uid": "co-creator"},
                     "cooperation_info": {"co_creators": [{"sec_uid": target}]}},
                ]}),
            ):
                self.callback(SimpleNamespace(
                    url=f"https://www.douyin.com/aweme/v1/web/{path}?sec_user_id={target}", ok=True,
                    json=AsyncMock(return_value=payload),
                ))
            await asyncio.sleep(0)

    collection = SimpleNamespace(
        check=AsyncMock(), before_action=AsyncMock(), check_response=AsyncMock(),
    )
    result = _run(collect_public_douyin(PublicPage(), collection, profile_url, MediaScan({}, 1)))
    assert [(item["work_id"], item["digg_count"], item["comment_count"]) for item in result["items"]] == [
        ("pinned-work", 31, 4),
    ]


def test_manual_deep_scan_queues_deep_mode_without_changing_regular_due_time(client):
    _seed_binding(client, platform="weixin_channels", account_id="manual-deep")
    task_id = client.post("/api/media/platform-collection/setup").json()[0]["schedule_id"]
    url = f"/api/media/schedules/{task_id}"
    task = client.get(url).json()
    assert task["supports_deep_scan"]
    task = client.put(url, json={**task, "deep_scan_enabled": False}).json()
    response = client.post(url + "/run?mode=deep")
    assert response.status_code == 200, response.text
    execution_id = response.json()["execution_id"]
    assert execution_id in client.captured
    assert client.get(url).json()["next_run_at"] == task["next_run_at"]
    assert client.post(url + "/run?mode=deep").status_code == 409

    async def verify():
        async with client.session_maker() as db:
            execution = await db.get(Execution, execution_id)
            assert execution.script_snapshot["media_scan"]["mode"] == "deep"
            assert execution.script_snapshot["media_scan"]["known_ids"] == []

    _run(verify())


def test_new_douyin_public_account_uses_only_available_viewer_and_reuses_schedule(client):
    viewer_id = _seed_binding(client, platform="douyin", account_id="viewer")

    async def set_ready():
        async with client.session_maker() as db:
            viewer = await db.get(AccountBinding, viewer_id)
            viewer.cookie_count = 1
            viewer.last_probe_status = "ok"
            await db.commit()

    _run(set_ready())
    endpoint = "/api/media/accounts/public/douyin"
    payload = {"profile_url": "https://www.douyin.com/user/MS4wLjABAAAAtestAutoViewer"}
    first = client.post(endpoint, json=payload)
    assert first.status_code == 201
    schedule_id = first.json()["schedule_id"]
    assert client.get(f"/api/media/schedules/{schedule_id}").json()["binding_id"] == viewer_id
    repeated = client.post(endpoint, json={**payload, "viewer_binding_id": viewer_id})
    assert repeated.json()["schedule_id"] == schedule_id
    anonymous = client.post(endpoint, json={
        "profile_url": payload["profile_url"] + "Anonymous", "viewer_binding_id": None,
    })
    assert anonymous.status_code == 201
    assert client.get(f"/api/media/schedules/{anonymous.json()['schedule_id']}").json()["binding_id"] is None
