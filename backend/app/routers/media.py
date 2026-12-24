"""媒体数据中心：媒体账号、作品数据、定时采集任务与自定义看板。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.routing import APIRoute
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.media import (
    MediaAccountDetailOut,
    MediaAccountOut,
    MediaAccountUpdate,
    PublicDouyinAccountCreate,
    PublicDouyinAccountOut,
    MediaAnalyticsOut,
    MediaDashboardCreate,
    MediaDashboardDuplicate,
    MediaDashboardOut,
    MediaDashboardUpdate,
    MediaIngestResult,
    MediaScheduleCreate,
    MediaScheduleOut,
    MediaScheduleRunResponse,
    MediaScheduleUpdate,
    MediaScriptTemplateCreate,
    MediaScriptTemplateOut,
    MediaTaskRunPageOut,
    MediaWorkDetailOut,
    MediaWorkPageOut,
)
from app.schemas.script import ScriptOut
from app.services import media_service as service
from app.services import script_service
from app.task_queue import QueueUnavailableError


class MediaHandler:
    def __init__(self, original):
        self.original = original

    async def __call__(self, request):
        try:
            return await self.original(request)
        except service.MediaError as exc:
            raise HTTPException(exc.status, detail=str(exc)) from exc
        except QueueUnavailableError as exc:
            raise HTTPException(503, detail="执行队列暂不可用，请稍后重试") from exc


class MediaRoute(APIRoute):
    def get_route_handler(self):
        return MediaHandler(super().get_route_handler())


router = APIRouter(route_class=MediaRoute)


# ---------------- 媒体账号 ----------------


@router.get("/accounts", response_model=list[MediaAccountOut])
async def list_accounts(
    platform: str | None = None, db: AsyncSession = Depends(get_db)
) -> Any:
    return await service.list_accounts(db, platform)


@router.post("/accounts/public/douyin", response_model=PublicDouyinAccountOut, status_code=201)
async def add_public_douyin_account(
    payload: PublicDouyinAccountCreate, db: AsyncSession = Depends(get_db)
) -> Any:
    return await service.add_public_douyin_account(
        db, payload.profile_url, viewer_binding_id=payload.viewer_binding_id,
        auto_select_viewer="viewer_binding_id" not in payload.model_fields_set,
    )


@router.get("/accounts/{account_id}", response_model=MediaAccountDetailOut)
async def get_account(account_id: int, db: AsyncSession = Depends(get_db)) -> Any:
    account = await service.get_account(db, account_id)
    if account is None:
        raise HTTPException(404, detail="媒体账号不存在")
    return await service.account_detail(db, account)


@router.put("/accounts/{account_id}", response_model=MediaAccountOut)
async def update_account(
    account_id: int, payload: MediaAccountUpdate, db: AsyncSession = Depends(get_db)
) -> Any:
    account = await service.get_account(db, account_id)
    if account is None:
        raise HTTPException(404, detail="媒体账号不存在")
    return await service.update_account(db, account, payload.model_dump(exclude_unset=True))


# ---------------- 作品数据 ----------------


@router.get("/works", response_model=MediaWorkPageOut)
async def list_works(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=200),
    platform: str | None = None,
    media_account_id: int | None = None,
    media_type: str | None = None,
    keyword: str | None = None,
    sort: str = "publish_at",
    order: str = "desc",
    db: AsyncSession = Depends(get_db),
) -> Any:
    return await service.list_works(
        db,
        skip=skip,
        limit=limit,
        platform=platform,
        media_account_id=media_account_id,
        media_type=media_type,
        keyword=keyword,
        sort=sort,
        order=order,
    )


@router.get("/works/{work_id}", response_model=MediaWorkDetailOut)
async def get_work(work_id: int, db: AsyncSession = Depends(get_db)) -> Any:
    from app.models.media import MediaWork

    work = await db.get(MediaWork, work_id)
    if work is None:
        raise HTTPException(404, detail="作品不存在")
    return work


@router.post("/works/import", response_model=MediaIngestResult)
async def import_works(
    payload: dict[str, Any] | None = None, db: AsyncSession = Depends(get_db)
) -> Any:
    ids = (payload or {}).get("execution_ids")
    return await service.import_executions(db, ids)


# ---------------- 数据看板与统计 ----------------


@router.get("/analytics", response_model=MediaAnalyticsOut)
async def get_analytics(
    platform: str | None = None,
    media_account_id: int | None = None,
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> Any:
    return await service.get_analytics(
        db, platform=platform, media_account_id=media_account_id, days=days
    )


@router.get("/dashboards", response_model=list[MediaDashboardOut])
async def list_dashboards(db: AsyncSession = Depends(get_db)) -> Any:
    return await service.list_dashboards(db)


@router.post("/dashboards", response_model=MediaDashboardOut, status_code=201)
async def create_dashboard(
    payload: MediaDashboardCreate, db: AsyncSession = Depends(get_db)
) -> Any:
    data = payload.model_dump()
    is_default = bool(data.pop("is_default", False))
    return await service.create_dashboard(db, data, is_default=is_default)


@router.get("/dashboards/{dashboard_id}", response_model=MediaDashboardOut)
async def get_dashboard(dashboard_id: int, db: AsyncSession = Depends(get_db)) -> Any:
    row = await service.get_dashboard(db, dashboard_id)
    if row is None:
        raise HTTPException(404, detail="看板不存在")
    return row


@router.put("/dashboards/{dashboard_id}", response_model=MediaDashboardOut)
async def update_dashboard(
    dashboard_id: int, payload: MediaDashboardUpdate, db: AsyncSession = Depends(get_db)
) -> Any:
    row = await service.get_dashboard(db, dashboard_id)
    if row is None:
        raise HTTPException(404, detail="看板不存在")
    return await service.update_dashboard(db, row, payload.model_dump())


@router.post("/dashboards/{dashboard_id}/duplicate", response_model=MediaDashboardOut, status_code=201)
async def duplicate_dashboard(
    dashboard_id: int, payload: MediaDashboardDuplicate, db: AsyncSession = Depends(get_db)
) -> Any:
    row = await service.get_dashboard(db, dashboard_id)
    if row is None:
        raise HTTPException(404, detail="看板不存在")
    return await service.duplicate_dashboard(db, row, payload.name)


@router.post("/dashboards/{dashboard_id}/set-default", response_model=MediaDashboardOut)
async def set_default_dashboard(
    dashboard_id: int, db: AsyncSession = Depends(get_db)
) -> Any:
    row = await service.get_dashboard(db, dashboard_id)
    if row is None:
        raise HTTPException(404, detail="看板不存在")
    return await service.set_default_dashboard(db, row)


@router.delete("/dashboards/{dashboard_id}", status_code=204)
async def delete_dashboard(
    dashboard_id: int, db: AsyncSession = Depends(get_db)
) -> None:
    row = await service.get_dashboard(db, dashboard_id)
    if row is None:
        raise HTTPException(404, detail="看板不存在")
    await service.delete_dashboard(db, row)
    return Response(status_code=204)


# ---------------- 定时采集任务 ----------------


@router.get("/schedules", response_model=list[MediaScheduleOut])
async def list_schedules(
    workspace_id: int | None = None, db: AsyncSession = Depends(get_db)
) -> Any:
    return await service.schedule_outputs(db, await service.list_schedules(db, workspace_id))


@router.post("/schedules", response_model=MediaScheduleOut, status_code=201)
async def create_schedule(
    payload: MediaScheduleCreate, db: AsyncSession = Depends(get_db)
) -> Any:
    task = await service.create_schedule(db, payload.model_dump())
    return (await service.schedule_outputs(db, [task]))[0]


@router.get("/schedules/{task_id}", response_model=MediaScheduleOut)
async def get_schedule(task_id: int, db: AsyncSession = Depends(get_db)) -> Any:
    task = await service.get_schedule(db, task_id)
    if task is None:
        raise HTTPException(404, detail="定时任务不存在")
    return (await service.schedule_outputs(db, [task]))[0]


@router.put("/schedules/{task_id}", response_model=MediaScheduleOut)
async def update_schedule(
    task_id: int, payload: MediaScheduleUpdate, db: AsyncSession = Depends(get_db)
) -> Any:
    task = await service.get_schedule(db, task_id)
    if task is None:
        raise HTTPException(404, detail="定时任务不存在")
    data = payload.model_dump()
    for field in ("deep_scan_enabled", "deep_scan_interval_days"):
        if field not in payload.model_fields_set:
            data[field] = getattr(task, field)
    task = await service.update_schedule(db, task, data)
    return (await service.schedule_outputs(db, [task]))[0]


@router.delete("/schedules/{task_id}", status_code=204)
async def delete_schedule(task_id: int, db: AsyncSession = Depends(get_db)) -> None:
    task = await service.get_schedule(db, task_id)
    if task is None:
        raise HTTPException(404, detail="定时任务不存在")
    await service.delete_schedule(db, task)
    return Response(status_code=204)


@router.post("/schedules/{task_id}/run", response_model=MediaScheduleRunResponse)
async def run_schedule_now(
    task_id: int, mode: Literal["normal", "deep"] = "normal", db: AsyncSession = Depends(get_db)
) -> Any:
    task = await service.get_schedule(db, task_id)
    if task is None:
        raise HTTPException(404, detail="定时任务不存在")
    run = await service.trigger_schedule(db, task, trigger="manual", force_deep=mode == "deep")
    return {
        "run_id": run.id,
        "execution_id": run.execution_id,
        "status": run.status,
        "error": run.error,
    }


@router.get("/schedules/{task_id}/runs", response_model=MediaTaskRunPageOut)
async def list_schedule_runs(
    task_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> Any:
    task = await service.get_schedule(db, task_id)
    if task is None:
        raise HTTPException(404, detail="定时任务不存在")
    return await service.list_task_runs(db, task_id, skip=skip, limit=limit)


@router.get("/runs", response_model=MediaTaskRunPageOut)
async def list_all_runs(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> Any:
    return await service.list_task_runs(db, None, skip=skip, limit=limit)


# ---------------- 采集脚本模板 ----------------


@router.get("/script-templates", response_model=list[MediaScriptTemplateOut])
async def list_script_templates() -> Any:
    return service.script_templates()


@router.post("/script-templates/{key}/scripts", response_model=ScriptOut, status_code=201)
async def create_script_from_template(
    key: str, payload: MediaScriptTemplateCreate, db: AsyncSession = Depends(get_db)
) -> Any:
    from app.engine.runner import validate_script_code

    try:
        validate_script_code(service.SCRIPT_TEMPLATES.get(key, {}).get("code", "pass"))
    except ValueError as exc:  # 模板自身错误，直接报 500 更合适，但这里转 400 提示
        raise HTTPException(400, detail=str(exc)) from exc
    return await service.create_script_from_template(
        db, key, payload.workspace_id, payload.binding_id
    )


@router.post("/platform-collection/setup")
async def setup_platform_collection(db: AsyncSession = Depends(get_db)) -> Any:
    """为每个启用的平台账号绑定新建（或复用）采集脚本与定时任务。"""
    return await service.provision_platform_collection(db)
