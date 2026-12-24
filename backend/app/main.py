import asyncio
from contextlib import asynccontextmanager, suppress
from app.services.browser_authoring_service import browser_sessions
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.database import AsyncSessionLocal, init_db, engine
from app.config import settings
from app.routers import (
    scripts,
    executions,
    skills,
    global_variables,
    account_bindings,
    browser_proxies,
    recordings,
    datasources,
    data_views,
    workspace,
    code,
    mcp as mcp_api,
    media,
)
from app.services import account_binding_service, log_stream_service, media_service
from app.engine.browser import BrowserOptions
from app.services.datasource_query_service import connection_manager
from app.task_queue import start_execution_backend, stop_execution_backend, queue_stats
from app.mcp import mcp, mount_mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as db:
        await media_service.migrate_media_collection(db)
    await start_execution_backend()
    sweeper = asyncio.create_task(browser_sessions.sweep())
    account_binding_service.start_probe_loop()
    media_service.start_scheduler()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        sweeper.cancel()
        with suppress(asyncio.CancelledError):
            await sweeper
        await browser_sessions.close_all()
        await media_service.stop_scheduler()
        await account_binding_service.stop_probe_loop()
        await account_binding_service.close_all()
        await stop_execution_backend()
        await connection_manager.dispose_all()
        await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(scripts.router, prefix="/api/scripts", tags=["scripts"])
app.include_router(executions.router, prefix="/api/executions", tags=["executions"])
app.include_router(skills.router, prefix="/api/skills", tags=["skills"])
app.include_router(
    global_variables.router, prefix="/api/global-variables", tags=["global-variables"]
)
app.include_router(
    account_bindings.router,
    prefix="/api/account-bindings",
    tags=["account-bindings"],
)
app.include_router(
    browser_proxies.router,
    prefix="/api/browser-proxies",
    tags=["browser-proxies"],
)
app.include_router(recordings.router, prefix="/api/recordings", tags=["recordings"])
app.include_router(datasources.router, prefix="/api/datasources", tags=["datasources"])
app.include_router(data_views.router, prefix="/api/data-views", tags=["data-views"])
app.include_router(data_views.public_router, prefix="/api/data", tags=["data"])
app.include_router(workspace.router, prefix="/api/workspaces", tags=["workspaces"])
app.include_router(code.router, prefix="/api/code", tags=["code"])
app.include_router(mcp_api.router, prefix="/api/mcp", tags=["mcp"])
app.include_router(media.router, prefix="/api/media", tags=["media"])
app.mount("/storage", StaticFiles(directory=settings.storage_dir), name="storage")


@app.get("/api/health")
async def health_check():
    return {
        "status": "ok",
        "execution_backend": settings.execution_backend,
        "database": engine.dialect.name,
        "queue": await queue_stats(),
        "browser": BrowserOptions().public_status(),
        "collection_policy": settings.collection_policy().public_status(),
    }


@app.websocket("/api/ws/executions/{execution_id}")
async def execution_websocket(websocket: WebSocket, execution_id: int):
    await log_stream_service.stream_execution_logs(websocket, execution_id)


# MCP 端点挂载：必须在所有路由注册之后，"/" 挂载作为兜底，仅接住 /mcp
mount_mcp(app)
