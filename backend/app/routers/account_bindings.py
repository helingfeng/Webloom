import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.account_binding import AccountBinding
from app.schemas.account_binding import (
    AccountBindingOut,
    AccountBindingUpdate,
    BindingProbeRequest,
    BindingSessionConfirmRequest,
    BindingSessionInput,
    BindingSessionOut,
    BindingSessionStartRequest,
    BindPlatformOut,
    ProbeSettingOut,
    ProbeSettingUpdate,
)
from app.services import account_binding_service
from app.services.account_binding_service import BindingSession

router = APIRouter()


def _session_out(session: BindingSession) -> dict:
    return {
        "session_id": session.id,
        "platform": session.platform.key,
        "platform_name": session.platform.name,
        "domain": session.platform.domain,
        "login_url": session.platform.login_url,
        "status": session.status,
        "error": session.error,
        "viewport_width": session.viewport_width,
        "viewport_height": session.viewport_height,
        "account_id": session.profile.account_id,
        "account_name": session.profile.account_name,
        "binding": (
            AccountBindingOut.model_validate(session.binding).model_dump(mode="json")
            if session.binding is not None
            else None
        ),
    }


async def _get_binding_or_404(db: AsyncSession, binding_id: int) -> AccountBinding:
    binding = await account_binding_service.get_binding(db, binding_id)
    if not binding:
        raise HTTPException(status_code=404, detail="Account binding not found")
    return binding


@router.get("/platforms", response_model=list[BindPlatformOut])
async def list_platforms() -> Any:
    return account_binding_service.platform_options()


@router.get("/probe-settings", response_model=ProbeSettingOut)
async def get_probe_settings(db: AsyncSession = Depends(get_db)) -> Any:
    enabled, interval = await account_binding_service.get_probe_setting(db)
    return {"enabled": enabled, "interval_seconds": interval}


@router.put("/probe-settings", response_model=ProbeSettingOut)
async def update_probe_settings(
    payload: ProbeSettingUpdate, db: AsyncSession = Depends(get_db)
) -> Any:
    try:
        enabled, interval = await account_binding_service.update_probe_setting(
            db, payload.enabled, payload.interval_seconds
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"enabled": enabled, "interval_seconds": interval}


@router.post("/probe-now", response_model=list[AccountBindingOut])
async def probe_now(db: AsyncSession = Depends(get_db)) -> Any:
    """立即对所有已启用且开启探针的绑定执行一次探测。"""
    await account_binding_service.run_due_probes()
    return await account_binding_service.list_bindings(db)


@router.get("", response_model=list[AccountBindingOut])
async def list_bindings(db: AsyncSession = Depends(get_db)) -> Any:
    return await account_binding_service.list_bindings(db)


@router.post("/binding-sessions", response_model=BindingSessionOut)
async def start_binding_session(
    payload: BindingSessionStartRequest,
) -> Any:
    try:
        session = await account_binding_service.start_binding_session(
            payload.platform, payload.binding_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _session_out(session)


@router.get("/binding-sessions/{session_id}", response_model=BindingSessionOut)
async def get_binding_session(session_id: int) -> Any:
    session = account_binding_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Binding session not found")
    return _session_out(session)


@router.post("/binding-sessions/{session_id}/cancel", response_model=BindingSessionOut)
async def cancel_binding_session(session_id: int) -> Any:
    session = account_binding_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Binding session not found")
    await account_binding_service.cancel_session(session)
    return _session_out(session)


@router.post("/binding-sessions/{session_id}/confirm", response_model=BindingSessionOut)
async def confirm_binding_session(session_id: int, payload: BindingSessionConfirmRequest) -> Any:
    session = account_binding_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Binding session not found")
    try:
        await account_binding_service.confirm_binding_session(
            session, payload.account_id, payload.account_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _session_out(session)


@router.post("/binding-sessions/{session_id}/input", response_model=BindingSessionOut)
async def send_binding_session_input(
    session_id: int, payload: BindingSessionInput
) -> Any:
    """内置浏览器画面交互：点击/移动/滚轮/输入/按键/导航，用于扫码异常、人机校验等人工操作。"""
    session = account_binding_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Binding session not found")
    try:
        await account_binding_service.send_input(
            session, payload.model_dump()
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _session_out(session)


@router.get("/binding-sessions/{session_id}/frame")
async def get_binding_session_frame(session_id: int) -> FileResponse:
    """扫码窗口实时画面：screencast 持续覆写临时帧文件，前端轮询展示。"""
    session = account_binding_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Binding session not found")
    try:
        data = await asyncio.to_thread(session.frame_file.read_bytes)
    except (FileNotFoundError, OSError):
        raise HTTPException(status_code=404, detail="Frame not available")
    if not data:
        raise HTTPException(status_code=404, detail="Frame not available")
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@router.put("/{binding_id}", response_model=AccountBindingOut)
async def update_binding(
    binding_id: int,
    payload: AccountBindingUpdate,
    db: AsyncSession = Depends(get_db),
) -> Any:
    binding = await _get_binding_or_404(db, binding_id)
    if payload.enabled is not None:
        binding = await account_binding_service.update_binding_enabled(
            db, binding, payload.enabled
        )
    if payload.probe_enabled is not None:
        binding = await account_binding_service.set_binding_probe_enabled(
            db, binding, payload.probe_enabled
        )
    return binding


@router.post("/{binding_id}/probe", response_model=AccountBindingOut)
async def probe_binding_now(
    binding_id: int, db: AsyncSession = Depends(get_db)
) -> Any:
    await _get_binding_or_404(db, binding_id)
    binding = await account_binding_service.probe_binding(binding_id)
    if binding is None:
        raise HTTPException(status_code=404, detail="Account binding not found")
    return binding


@router.delete("/{binding_id}", status_code=204)
async def delete_binding(
    binding_id: int, db: AsyncSession = Depends(get_db)
) -> None:
    binding = await _get_binding_or_404(db, binding_id)
    await account_binding_service.delete_binding(db, binding)
