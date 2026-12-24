from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.browser_proxy import BrowserProxy
from app.schemas.browser_proxy import (
    BrowserProxyCreate,
    BrowserProxyOut,
    BrowserProxyUpdate,
    ProxySettingOut,
    ProxySettingUpdate,
)
from app.services import browser_proxy_service

router = APIRouter()


async def _get_proxy_or_404(db: AsyncSession, proxy_id: int) -> BrowserProxy:
    proxy = await browser_proxy_service.get_proxy(db, proxy_id)
    if not proxy:
        raise HTTPException(status_code=404, detail="Browser proxy not found")
    return proxy


@router.get("", response_model=list[BrowserProxyOut])
async def list_browser_proxies(db: AsyncSession = Depends(get_db)) -> Any:
    return await browser_proxy_service.list_proxies(db)


@router.post("", response_model=BrowserProxyOut, status_code=201)
async def create_browser_proxy(
    payload: BrowserProxyCreate, db: AsyncSession = Depends(get_db)
) -> Any:
    try:
        return await browser_proxy_service.create_proxy(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/settings", response_model=ProxySettingOut)
async def get_proxy_settings(db: AsyncSession = Depends(get_db)) -> Any:
    return await browser_proxy_service.setting_summary(db)


@router.put("/settings", response_model=ProxySettingOut)
async def update_proxy_settings(
    payload: ProxySettingUpdate, db: AsyncSession = Depends(get_db)
) -> Any:
    try:
        await browser_proxy_service.update_setting(
            db, payload.enabled, payload.strategy
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await browser_proxy_service.setting_summary(db)


@router.get("/{proxy_id}", response_model=BrowserProxyOut)
async def get_browser_proxy(proxy_id: int, db: AsyncSession = Depends(get_db)) -> Any:
    return await _get_proxy_or_404(db, proxy_id)


@router.put("/{proxy_id}", response_model=BrowserProxyOut)
async def update_browser_proxy(
    proxy_id: int,
    payload: BrowserProxyUpdate,
    db: AsyncSession = Depends(get_db),
) -> Any:
    proxy = await _get_proxy_or_404(db, proxy_id)
    try:
        return await browser_proxy_service.update_proxy(db, proxy, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{proxy_id}", status_code=204)
async def delete_browser_proxy(
    proxy_id: int, db: AsyncSession = Depends(get_db)
) -> None:
    proxy = await _get_proxy_or_404(db, proxy_id)
    await browser_proxy_service.delete_proxy(db, proxy)
