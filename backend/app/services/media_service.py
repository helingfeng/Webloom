"""媒体数据服务：媒体账号、作品数据入库、定时采集调度与数据看板聚合。

数据来源：
- 媒体账号：由「账号绑定」同步，并按作品数据汇总统计；
- 作品数据：脚本执行成功后按输出约定 `OUTPUTS["items"]` 自动入库（也支持手动导入历史执行）；
- 定时采集：按固定间隔或 5 段 cron 触发已保存的采集脚本；
- 看板：默认看板 + 自定义看板组件配置。
"""

import asyncio
import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import settings
from app.database import AsyncSessionLocal
from app.engine.douyin_public import PUBLIC_DOUYIN_MARKER, normalize_douyin_profile_url
from app.engine.media_cover import work_cover_url
from app.engine.media_fields import WORK_STAT_KEYS
from app.engine.media_scan import (
    MARKER as MEDIA_SCAN_MARKER,
    PUBLIC_DEEP_ACTION_LIMIT,
    PUBLIC_DEEP_TIMEOUT,
)
from app.engine.parameters import effective_start_url, normalize_definitions, resolve_inputs
from app.models.account_binding import AccountBinding
from app.models.execution import Execution
from app.models.media import (
    MediaAccount,
    MediaDashboard,
    MediaScheduleTask,
    MediaTaskRun,
    MediaWork,
)
from app.models.script import Script
from app.models.workspace import Workspace
from app.schemas.media import MediaScheduleOut
from app.services.script_run_service import start_script_execution
from app.task_queue import QueueUnavailableError

# 作品字段别名（兼容不同平台 / 脚本的输出命名）
WORK_ID_KEYS = ("work_id", "aweme_id", "note_id", "item_id", "bvid", "aid", "id")
TITLE_KEYS = ("title", "item_title", "desc")
DESC_KEYS = ("desc", "description", "title")
URL_KEYS = ("share_url", "url", "link")
WORK_FIELD_ALIASES = (
    WORK_ID_KEYS, TITLE_KEYS, *WORK_STAT_KEYS.values(), URL_KEYS,
    ("duration_seconds", "duration"),
    ("create_time", "publish_time", "create_timestamp", "publish_at", "pubdate"),
)

SCHEDULE_POLL_SECONDS = 10
MAX_CRON_YEARS = 4


class MediaError(ValueError):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.status = status


# ---------------- 通用工具 ----------------


def _pick(item: dict, keys: tuple[str, ...], default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return default


def _to_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        try:
            return max(0, int(float(text)))
        except ValueError:
            return 0
    return 0


def _to_float(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return 0.0
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # 毫秒时间戳
            ts /= 1000
        if ts <= 0:
            return None
        try:
            return datetime.fromtimestamp(ts)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit():
            return _parse_datetime(int(text))
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d",
        ):
            try:
                return datetime.strptime(text[:19], fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return None


def _platform_label(platform: str, fallback: str = "") -> str:
    if fallback:
        return fallback
    from app.services.account_binding_service import PLATFORMS

    item = PLATFORMS.get(platform)
    return item.name if item else platform


# ---------------- 媒体账号 ----------------


def _account_out(account: MediaAccount) -> MediaAccount:
    return account


MEDIA_WORKSPACE = "媒体采集"
LEGACY_MEDIA_WORKSPACES = ("抖音采集", "抖音主站采集", "哔哩哔哩采集", "小红书采集", "视频号采集")


async def _lock_media_workspace(db: AsyncSession) -> Workspace:
    """以共享空间记录串行化媒体写入，覆盖 API 与独立 worker。"""
    values = {"name": MEDIA_WORKSPACE, "description": "媒体平台采集脚本与定时任务"}
    if db.get_bind().dialect.name == "mysql":
        stmt = mysql_insert(Workspace).values(**values).on_duplicate_key_update(name=MEDIA_WORKSPACE)
    else:
        stmt = sqlite_insert(Workspace).values(**values).on_conflict_do_nothing(index_elements=["name"])
    await db.execute(stmt)
    return (await db.scalars(
        select(Workspace).where(Workspace.name == MEDIA_WORKSPACE).with_for_update()
    )).one()


def _media_platforms(platform: str) -> tuple[str, ...]:
    if platform in ("douyin", "douyin_creator"):
        return ("douyin", "douyin_creator")
    return (platform,)


async def _merge_media_accounts(db: AsyncSession, account: MediaAccount, duplicate: MediaAccount) -> None:
    existing = {
        work.work_id: work for work in await db.scalars(
            select(MediaWork).where(MediaWork.media_account_id == account.id)
        )
    }
    for work in await db.scalars(select(MediaWork).where(MediaWork.media_account_id == duplicate.id)):
        target = existing.get(work.work_id)
        if target is None:
            work.media_account_id = account.id
            work.platform = account.platform
            work.platform_name = account.platform_name
            continue
        if work.last_collected_at > target.last_collected_at:
            for field in normalize_work_item({}):
                if field not in ("work_id", "raw", "cover_url"):
                    setattr(target, field, getattr(work, field))
            target.cover_url = work.cover_url or target.cover_url
            target.raw = {**(target.raw or {}), **(work.raw or {})}
            target.last_collected_at = work.last_collected_at
            target.binding_id = work.binding_id
        target.cover_url = target.cover_url or work.cover_url
        target.first_collected_at = min(target.first_collected_at, work.first_collected_at)
        await db.delete(work)
    for field in ("account_name", "avatar_url", "bio", "follower_count", "following_count", "claimed_works_count"):
        value = getattr(duplicate, field)
        if value not in (None, "") and (
            getattr(account, field) in (None, "") or duplicate.updated_at > account.updated_at
        ):
            setattr(account, field, value)
    binding_ids = {
        *(account.extra or {}).get("source_binding_ids", []),
        *(duplicate.extra or {}).get("source_binding_ids", []),
    }
    binding_ids.update(binding_id for binding_id in (account.binding_id, duplicate.binding_id) if binding_id is not None)
    account.extra = {
        **(duplicate.extra or {}), **(account.extra or {}), "source_binding_ids": sorted(binding_ids),
    }
    await db.execute(update(MediaScheduleTask).where(
        MediaScheduleTask.media_account_id == duplicate.id
    ).values(media_account_id=account.id))
    binding_id = duplicate.binding_id
    await db.delete(duplicate)
    await db.flush()
    if binding_id is not None and (
        account.binding_id is None or await db.get(AccountBinding, account.binding_id) is None
    ):
        account.binding_id = binding_id
    latest = max(filter(None, (account.latest_collection_at, duplicate.latest_collection_at)), default=None)
    await recompute_account_stats(db, account)
    if latest is not None:
        account.latest_collection_at = max(latest, account.latest_collection_at or latest)


async def _resolve_media_account(
    db: AsyncSession, platform: str, platform_name: str, account_id: str | None,
    account_name: str, binding: AccountBinding | None, *,
    source_script_id: int | None = None, work_ids: list[str] | None = None,
) -> MediaAccount:
    matches = []
    if account_id:
        matches.append(
            MediaAccount.platform.in_(_media_platforms(platform)) & (MediaAccount.account_id == account_id)
        )
    if binding is not None:
        matches.append(MediaAccount.binding_id == binding.id)
    if not matches and source_script_id is not None:
        matches.append(
            MediaAccount.account_id.is_(None)
            & MediaAccount.binding_id.is_(None)
            & (MediaAccount.extra["source_script_id"].as_integer() == source_script_id)
        )
    rows = list(await db.scalars(
        select(MediaAccount).where(or_(*matches)).order_by(MediaAccount.id)
    )) if matches else []
    if binding is not None and not any(row.binding_id == binding.id for row in rows):
        for candidate in await db.scalars(select(MediaAccount).where(
            MediaAccount.platform.in_(_media_platforms(platform))
        )):
            if binding.id in (candidate.extra or {}).get("source_binding_ids", []) and (
                not account_id or not candidate.account_id or candidate.account_id == account_id
            ) and candidate not in rows:
                rows.append(candidate)
    if work_ids and platform in _media_platforms("douyin"):
        # 两个抖音入口的本人作品使用相同作品 ID，可识别尚无账号 ID 的旧记录。
        for offset in range(0, len(work_ids), 500):
            candidates = await db.scalars(select(MediaAccount).join(
                MediaWork, MediaWork.media_account_id == MediaAccount.id
            ).where(
                MediaAccount.platform.in_(_media_platforms(platform)),
                MediaWork.work_id.in_(work_ids[offset:offset + 500]),
            ))
            for candidate in candidates.unique():
                known_ids = {row.account_id for row in rows if row.account_id}
                if account_id:
                    known_ids.add(account_id)
                if candidate not in rows and (
                    not candidate.account_id or not known_ids or candidate.account_id in known_ids
                ):
                    rows.append(candidate)
    if rows:
        account, *duplicates = sorted(rows, key=lambda row: row.id)
        account_id = account_id or next((row.account_id for row in rows if row.account_id), None)
        for duplicate in duplicates:
            await _merge_media_accounts(db, account, duplicate)
        if account_id:
            account.account_id = account_id
        if binding is not None and (
            account.binding_id is None or await db.get(AccountBinding, account.binding_id) is None
        ):
            account.binding_id = binding.id
        if binding is not None and binding.id != account.binding_id:
            binding_ids = set((account.extra or {}).get("source_binding_ids", []))
            binding_ids.add(binding.id)
            account.extra = {**(account.extra or {}), "source_binding_ids": sorted(binding_ids)}
        return account

    account = MediaAccount(
        binding_id=binding.id if binding is not None else None,
        platform=platform,
        platform_name=_platform_label(platform, platform_name),
        account_id=account_id,
        account_name=account_name,
        extra={"source_script_id": source_script_id} if not account_id and binding is None else {},
    )
    db.add(account)
    await db.flush()
    return account


async def sync_accounts_from_bindings(db: AsyncSession) -> list[MediaAccount]:
    """按平台账号 ID 同步；未识别的账号以绑定 ID 暂存。"""
    await _lock_media_workspace(db)
    bindings = list(await db.scalars(select(AccountBinding).order_by(AccountBinding.id)))
    changed = {}
    for binding in bindings:
        account = await _resolve_media_account(
            db, binding.platform, binding.platform_name, binding.account_id,
            binding.account_name or "", binding,
        )
        if binding.account_name and not account.account_name:
            account.account_name = binding.account_name
        changed[account.id] = account
    await db.commit()
    return list(changed.values())


async def list_accounts(
    db: AsyncSession, platform: str | None = None
) -> list[MediaAccount]:
    await sync_accounts_from_bindings(db)
    stmt = select(MediaAccount).order_by(
        MediaAccount.total_play_count.desc(), MediaAccount.id
    )
    if platform:
        stmt = stmt.where(MediaAccount.platform.in_(_media_platforms(platform)))
    return list((await db.execute(stmt)).scalars())


async def get_account(db: AsyncSession, account_id: int) -> MediaAccount | None:
    return await db.get(MediaAccount, account_id)


async def update_account(
    db: AsyncSession, account: MediaAccount, payload: dict
) -> MediaAccount:
    for field in ("account_name", "avatar_url", "bio"):
        if payload.get(field) is not None:
            value = payload[field].strip() if isinstance(payload[field], str) else payload[field]
            setattr(account, field, value)
    for field in ("follower_count", "following_count"):
        if field in payload and payload[field] is not None:
            setattr(account, field, int(payload[field]))
    await db.commit()
    await db.refresh(account)
    return account


async def account_detail(db: AsyncSession, account: MediaAccount) -> dict:
    latest = await db.scalar(
        select(func.max(MediaWork.publish_at)).where(
            MediaWork.media_account_id == account.id
        )
    )
    data = {
        key: getattr(account, key)
        for key in MediaAccount.__table__.columns.keys()
    }
    data["latest_work_at"] = latest
    data["avg_play_count"] = (
        round(account.total_play_count / account.works_count, 1)
        if account.works_count
        else 0
    )
    if account.binding_id is not None:
        binding = await db.get(AccountBinding, account.binding_id)
        if binding is not None:
            data["binding_enabled"] = binding.enabled
            data["binding_probe_status"] = binding.last_probe_status
    else:
        data.setdefault("binding_enabled", None)
        data.setdefault("binding_probe_status", "")
    return data


async def recompute_account_stats(db: AsyncSession, account: MediaAccount) -> MediaAccount:
    """按已入库作品重新汇总账号统计。"""
    rows = list(
        (
            await db.execute(
                select(
                    func.count(MediaWork.id),
                    func.coalesce(func.sum(MediaWork.play_count), 0),
                    func.coalesce(func.sum(MediaWork.digg_count), 0),
                    func.coalesce(func.sum(MediaWork.comment_count), 0),
                    func.coalesce(func.sum(MediaWork.share_count), 0),
                    func.coalesce(func.sum(MediaWork.collect_count), 0),
                    func.max(MediaWork.last_collected_at),
                ).where(MediaWork.media_account_id == account.id)
            )
        ).one()
    )
    account.works_count = int(rows[0] or 0)
    account.total_play_count = int(rows[1] or 0)
    account.total_digg_count = int(rows[2] or 0)
    account.total_comment_count = int(rows[3] or 0)
    account.total_share_count = int(rows[4] or 0)
    account.total_collect_count = int(rows[5] or 0)
    if rows[6] is not None:
        account.latest_collection_at = rows[6]
    return account


# ---------------- 作品入库 ----------------


def normalize_work_item(item: dict) -> dict:
    """把不同平台的作品字段归一化为 MediaWork 字段。"""
    work_id = str(_pick(item, WORK_ID_KEYS, "")).strip()
    title = str(_pick(item, TITLE_KEYS, "") or "").strip()
    desc = str(_pick(item, DESC_KEYS, "") or "").strip()
    media_type = str(item.get("media_type") or "").strip()
    if not media_type:
        media_type = "视频" if item.get("duration_seconds") or item.get("video") else ""
    if not title:
        title = desc[:120]
    return {
        "work_id": work_id,
        "title": title[:500],
        "description": desc,
        "media_type": media_type[:32],
        "duration_seconds": _to_float(item.get("duration_seconds") or item.get("duration")),
        "image_count": _to_int(item.get("image_count")),
        "publish_at": _parse_datetime(
            item.get("create_time")
            or item.get("publish_time")
            or item.get("create_timestamp")
            or item.get("publish_at")
            or item.get("pubdate")
        ),
        "url": str(_pick(item, URL_KEYS, "") or ""),
        "cover_url": work_cover_url(item),
        **{name: _to_int(_pick(item, aliases, 0)) for name, aliases in WORK_STAT_KEYS.items()},
        "raw": item,
    }


def _public_douyin_target(code: str, start_url: str, inherit_global: bool) -> str | None:
    if inherit_global or PUBLIC_DOUYIN_MARKER not in code:
        return None
    try:
        return normalize_douyin_profile_url(start_url)
    except ValueError:
        return None


async def _public_douyin_account(db: AsyncSession, url: str) -> MediaAccount | None:
    return await db.scalar(select(MediaAccount).where(
        MediaAccount.platform.in_(_media_platforms("douyin")),
        MediaAccount.extra["public_profile_url"].as_string() == url,
    ).order_by(MediaAccount.id).limit(1))


async def _resolve_execution_binding(
    db: AsyncSession, execution: Execution
) -> AccountBinding | None:
    snapshot = execution.script_snapshot or {}
    binding_ids = snapshot.get("binding_ids") or []
    for raw in binding_ids:
        try:
            binding = await db.get(AccountBinding, int(raw))
        except (TypeError, ValueError):
            continue
        if binding is not None:
            return binding
    host = ""
    start_url = effective_start_url(snapshot.get("start_url") or "", execution.inputs or {})
    if start_url:
        try:
            from urllib.parse import urlsplit

            host = urlsplit(start_url).hostname or ""
        except ValueError:
            host = ""
    if not host:
        return None
    bindings = list(
        (
            await db.execute(
                select(AccountBinding)
                .where(AccountBinding.enabled.is_(True))
                .order_by(AccountBinding.id)
            )
        ).scalars()
    )
    for binding in bindings:
        domain = (binding.domain or "").lower()
        target = host.lower()
        if domain and (target == domain or target.endswith("." + domain)):
            return binding
    return None


def _extract_items(outputs: dict) -> list[dict]:
    items = outputs.get("items")
    if isinstance(items, list):
        return [i for i in items if isinstance(i, dict)]
    # 兼容输出直接是列表
    for value in outputs.values():
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            return value
    return []


async def ingest_execution(
    db: AsyncSession,
    execution: Execution,
    *,
    commit: bool = True,
    require_success: bool = True,
) -> dict:
    """把一次成功执行的输出作品数据幂等入库，并刷新账号统计。"""
    if require_success and execution.status != "success":
        return {"created": 0, "updated": 0, "account": None}
    outputs = execution.outputs or {}
    items = _extract_items(outputs)
    account_info = outputs.get("account") if isinstance(outputs.get("account"), dict) else {}
    if not items and not account_info:
        return {"created": 0, "updated": 0, "account": None}

    await _lock_media_workspace(db)
    snapshot = execution.script_snapshot or {}
    public_url = _public_douyin_target(
        snapshot.get("code") or "", snapshot.get("start_url") or "",
        snapshot.get("inherit_global", True),
    )
    public_account = await _public_douyin_account(db, public_url) if public_url else None
    if public_url and (public_account is None or outputs.get("public_profile_url") != public_url):
        return {"created": 0, "updated": 0, "account": None}
    binding = None if public_url else await _resolve_execution_binding(db, execution)
    platform = "douyin" if public_url else str(snapshot.get("platform") or outputs.get("platform") or "")
    if not platform:
        start_url = effective_start_url(snapshot.get("start_url") or "", execution.inputs or {})
        from urllib.parse import urlsplit
        host = urlsplit(start_url).hostname
        platform = next((
            template["platform"] for template in SCRIPT_TEMPLATES.values()
            if template["start_url"] and urlsplit(template["start_url"]).hostname == host
        ), "")
    if binding is not None:
        platform = binding.platform
    author_ids = {str(item["author_id"]).strip() for item in items if item.get("author_id")}
    reported_id = str(account_info.get("account_id") or outputs.get("account_id") or "").strip()
    if public_account is not None and (
        reported_id and public_account.account_id and public_account.account_id != reported_id
    ):
        return {"created": 0, "updated": 0, "account": None}
    if public_account is not None and reported_id:
        # 先让同一 UID 的已有账号参与归并，账号与定时任务仍沿用统一入库路径。
        public_account.account_id = reported_id
        await db.flush()
    # 历史小红书脚本输出 red_num，绑定使用内部 userId。
    if (
        binding is not None and platform != "xiaohongshu_creator"
        and binding.account_id and reported_id and binding.account_id != reported_id
    ):
        return {"created": 0, "updated": 0, "account": None}
    author_id = next(iter(author_ids)) if len(author_ids) == 1 else None
    if binding is not None and platform in _media_platforms("douyin"):
        # 已保存的旧模板可能输出抖音号作为 author_id；该值与账号资料 UID 不同。
        author_id = None
    account_id = (binding.account_id if binding is not None else None) or reported_id or author_id
    account_name = str(
        account_info.get("account_name") or outputs.get("account_name")
        or next((item["author_name"] for item in items if item.get("author_name")), "")
        or (binding.account_name if binding is not None else "") or ""
    )
    work_items = {}
    for item in items:
        work_id = str(_pick(item, WORK_ID_KEYS)).strip()
        if work_id:
            work_items.setdefault(work_id, {}).update(
                {key: value for key, value in item.items() if value not in (None, "")}
            )
    work_ids = list(work_items)
    account = public_account if public_account is not None and not reported_id else await _resolve_media_account(
        db, platform, binding.platform_name if binding is not None else "",
        account_id, account_name, binding, source_script_id=execution.target_id, work_ids=work_ids,
    )
    observed_at = execution.finished_at or execution.started_at or datetime.now()
    if public_account is not None and (account.latest_collection_at is None or observed_at >= account.latest_collection_at):
        extra = dict(account.extra or {})
        if outputs.get("public_work_list_unavailable") is True:
            extra["public_work_list_unavailable"] = True
        elif items or outputs.get("account_total") == 0:
            extra.pop("public_work_list_unavailable", None)
        account.extra = extra
    if account.latest_collection_at is None or observed_at >= account.latest_collection_at:
        if account_name:
            account.account_name = account_name
        for key in ("avatar_url", "bio"):
            if account_info.get(key) is not None:
                setattr(account, key, str(account_info[key]))
        for key in ("follower_count", "following_count"):
            if account_info.get(key) is not None:
                setattr(account, key, _to_int(account_info[key]))
        claimed = outputs.get("account_total")
        if claimed is not None:
            try:
                account.claimed_works_count = max(0, int(claimed))
            except (TypeError, ValueError):
                pass

    # 采集到的账号 ID / 昵称回填到账号绑定，绑定列表可直接显示账号名
    if binding is not None and (not binding.account_id or not binding.account_name):
        new_account_id = binding.account_id or account.account_id
        new_account_name = binding.account_name or account.account_name
        conflict = False
        if new_account_id and new_account_id != binding.account_id:
            conflict = (
                await db.scalar(
                    select(AccountBinding.id).where(
                        AccountBinding.platform == binding.platform,
                        AccountBinding.account_id == new_account_id,
                        AccountBinding.id != binding.id,
                    )
                )
            ) is not None
        if not conflict:
            binding.account_id = new_account_id
            binding.account_name = new_account_name
    created = updated = 0
    for offset in range(0, len(work_ids), 500):
        batch = work_ids[offset:offset + 500]
        existing_rows = {
            row.work_id: row for row in await db.scalars(select(MediaWork).where(
                MediaWork.media_account_id == account.id, MediaWork.work_id.in_(batch)
            ))
        }
        for work_id in batch:
            item = work_items[work_id]
            row = existing_rows.get(work_id)
            if row is None:
                db.add(MediaWork(
                    media_account_id=account.id,
                    binding_id=binding.id if binding is not None else None,
                    platform=account.platform,
                    platform_name=account.platform_name,
                    account_name=account.account_name,
                    first_collected_at=observed_at,
                    last_collected_at=observed_at,
                    **normalize_work_item(item),
                ))
                created += 1
                continue
            row.first_collected_at = min(row.first_collected_at, observed_at)
            if observed_at < row.last_collected_at:
                if not row.cover_url and (cover := work_cover_url(item)):
                    row.cover_url = cover
                    updated += 1
                continue
            raw = dict(row.raw or {})
            # 若新数据改用了另一个别名，先移除旧别名，避免覆盖本次采集值。
            for aliases in WORK_FIELD_ALIASES:
                if any(key in item for key in aliases):
                    for key in aliases:
                        raw.pop(key, None)
            cover = work_cover_url(item) or row.cover_url or work_cover_url(raw)
            raw.update(item)
            if cover:
                raw["cover_url"] = cover
            for key, value in normalize_work_item(raw).items():
                setattr(row, key, value)
            row.account_name = account.account_name
            row.binding_id = binding.id if binding is not None else row.binding_id
            row.last_collected_at = observed_at
            updated += 1

    await db.flush()
    latest = account.latest_collection_at
    await recompute_account_stats(db, account)
    account.latest_collection_at = max(filter(None, (latest, account.latest_collection_at, observed_at)))
    if commit:
        await db.commit()
        await db.refresh(account)
    return {"created": created, "updated": updated, "account": account}


async def import_executions(
    db: AsyncSession, execution_ids: list[int] | None = None
) -> dict:
    """手动把历史成功执行的作品数据导入媒体库（不限定时任务）。"""
    await _lock_media_workspace(db)
    if execution_ids:
        ids = sorted(set(execution_ids))
        rows = list(
            (
                await db.execute(
                    select(Execution).where(
                        Execution.id.in_(ids), Execution.target_type == "script"
                    )
                )
            ).scalars()
        )
    else:
        # 每个脚本最近一次成功的执行
        latest_ids = (
            await db.execute(
                select(func.max(Execution.id))
                .where(
                    Execution.target_type == "script",
                    Execution.status == "success",
                )
                .group_by(Execution.target_id)
            )
        ).scalars().all()
        rows = list(
            (
                await db.execute(
                    select(Execution).where(Execution.id.in_([i for i in latest_ids if i]))
                )
            ).scalars()
        )
    total_created = total_updated = executions_done = 0
    accounts: set[int] = set()
    for execution in rows:
        result = await ingest_execution(db, execution, commit=False)
        total_created += result["created"]
        total_updated += result["updated"]
        if result["account"] is not None:
            accounts.add(result["account"].id)
        if result["created"] or result["updated"]:
            executions_done += 1
    await db.commit()
    return {
        "executions": executions_done,
        "works_created": total_created,
        "works_updated": total_updated,
        "accounts_affected": len(accounts),
    }


# ---------------- 作品查询 ----------------

WORK_SORT_COLUMNS = {
    "publish_at": MediaWork.publish_at,
    "play_count": MediaWork.play_count,
    "digg_count": MediaWork.digg_count,
    "comment_count": MediaWork.comment_count,
    "share_count": MediaWork.share_count,
    "collect_count": MediaWork.collect_count,
    "last_collected_at": MediaWork.last_collected_at,
    "created_at": MediaWork.created_at,
}


async def list_works(
    db: AsyncSession,
    *,
    skip: int = 0,
    limit: int = 20,
    platform: str | None = None,
    media_account_id: int | None = None,
    media_type: str | None = None,
    keyword: str | None = None,
    sort: str = "publish_at",
    order: str = "desc",
) -> dict:
    stmt = select(MediaWork)
    totals_stmt = select(
        func.count(MediaWork.id),
        func.coalesce(func.sum(MediaWork.play_count), 0),
        func.coalesce(func.sum(MediaWork.digg_count), 0),
        func.coalesce(func.sum(MediaWork.comment_count), 0),
        func.coalesce(func.sum(MediaWork.share_count), 0),
        func.coalesce(func.sum(MediaWork.collect_count), 0),
    )
    conditions = []
    if platform:
        conditions.append(MediaWork.platform.in_(_media_platforms(platform)))
    if media_account_id:
        conditions.append(MediaWork.media_account_id == media_account_id)
    if media_type:
        conditions.append(MediaWork.media_type == media_type)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        conditions.append(
            or_(
                MediaWork.title.ilike(like),
                MediaWork.description.ilike(like),
                MediaWork.work_id.ilike(like),
                MediaWork.account_name.ilike(like),
                MediaWork.media_type.ilike(like),
            )
        )
    stmt = stmt.where(*conditions)
    total, plays, likes, comments, shares, collects = (
        await db.execute(totals_stmt.where(*conditions))
    ).one()
    column = WORK_SORT_COLUMNS.get(sort, MediaWork.publish_at)
    ordered = column.asc() if order == "asc" else column.desc()
    rows = (
        (
            await db.execute(
                stmt.order_by(ordered.nulls_last(), MediaWork.id.desc())
                .offset(skip)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": rows,
        "total": total,
        "summary": {"play_count": plays, "digg_count": likes, "engagement": likes + comments + shares + collects},
    }


# ---------------- 定时采集：cron 解析 ----------------


def _parse_cron_field(field: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise MediaError("cron 表达式不能包含空字段")
        step = 1
        if "/" in part:
            base, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) <= 0:
                raise MediaError("cron 步长必须是正整数")
            step = int(step_text)
        else:
            base = part
        if base == "*":
            start, end = low, high
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            if not (start_text.isdigit() and end_text.isdigit()):
                raise MediaError(f"cron 字段格式错误：{field}")
            start, end = int(start_text), int(end_text)
        else:
            if not base.isdigit():
                raise MediaError(f"cron 字段格式错误：{field}")
            start = end = int(base)
        if start < low or end > high or start > end:
            raise MediaError(f"cron 字段超出范围 {low}-{high}：{field}")
        values.update(range(start, end + 1, step))
    return values


_CRON_FIELDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def parse_cron(expr: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    text = (expr or "").strip()
    parts = text.split()
    if len(parts) != 5:
        raise MediaError("cron 表达式需为 5 段：分 时 日 月 周，例如 0 9 * * *")
    parsed = []
    for part, (low, high) in zip(parts, _CRON_FIELDS):
        values = _parse_cron_field(part, low, high)
        parsed.append(values)
    minutes, hours, days, months, weekdays = parsed
    if 7 in weekdays:
        weekdays.add(0)  # 0 与 7 都表示周日
    return minutes, hours, days, months, weekdays


def next_cron_time(expr: str, after: datetime | None = None) -> datetime:
    """计算 after 之后（不含 after）下一次匹配 cron 的时间。"""
    minutes, hours, days, months, weekdays = parse_cron(expr)
    current = (after or datetime.now()).replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = current + timedelta(days=366 * MAX_CRON_YEARS)
    while current <= limit:
        if current.month not in months or current.day not in days or (current.weekday() + 1) % 7 not in weekdays:
            # 按天跳过
            current = (current + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if current.hour not in hours:
            current = (current + timedelta(hours=1)).replace(minute=0)
            continue
        if current.minute not in minutes:
            current += timedelta(minutes=1)
            continue
        return current
    raise MediaError("cron 表达式在未来数年内没有可执行时间，请检查日期/周设置")


# ---------------- 定时采集任务 ----------------


def _schedule_inputs(script: Script, inputs: dict) -> dict:
    definitions = normalize_definitions(script.inputs or [])
    return resolve_inputs(definitions, inputs or {})


async def _validate_schedule(db: AsyncSession, payload: dict) -> dict:
    workspace = await db.get(Workspace, payload["workspace_id"])
    if workspace is None:
        raise MediaError("所属项目空间不存在")
    script = await db.get(Script, payload["script_id"])
    if script is None:
        raise MediaError("采集脚本不存在")
    if not (script.workspace_id is None or script.workspace_id == payload["workspace_id"]):
        raise MediaError("采集脚本不属于所选项目空间")
    try:
        inputs = _schedule_inputs(script, payload.get("inputs") or {})
    except ValueError as exc:
        raise MediaError(f"输入参数不合法：{exc}") from exc
    binding: AccountBinding | None = None
    if payload.get("binding_id"):
        binding = await db.get(AccountBinding, payload["binding_id"])
        if binding is None:
            raise MediaError("所选账号绑定不存在")
        if _public_douyin_target(script.code, script.start_url, script.inherit_global) and (
            binding.platform != "douyin" or not binding.enabled or binding.last_probe_status == "invalid"
        ):
            raise MediaError("请选择登录有效的抖音主站账号作为访客")
    media_account: MediaAccount | None = None
    if payload.get("media_account_id"):
        media_account = await db.get(MediaAccount, payload["media_account_id"])
        if media_account is None:
            raise MediaError("所选媒体账号不存在")
    platform = payload.get("platform") or ""
    if not platform:
        if binding is not None:
            platform = binding.platform
        elif media_account is not None:
            platform = media_account.platform
    schedule_type = payload.get("schedule_type") or "interval"
    cron_expr = (payload.get("cron_expr") or "").strip()
    if schedule_type == "cron":
        if not cron_expr:
            raise MediaError("cron 类型必须填写 cron 表达式")
        next_cron_time(cron_expr)  # 校验表达式
    else:
        cron_expr = ""
    payload = dict(payload)
    payload["inputs"] = inputs
    payload["platform"] = platform
    payload["cron_expr"] = cron_expr
    return payload


def _compute_next_run(task: MediaScheduleTask, after: datetime | None = None) -> datetime | None:
    if not task.enabled:
        return None
    base = after or datetime.now()
    if task.schedule_type == "cron":
        return next_cron_time(task.cron_expr, base)
    return base + timedelta(minutes=max(1, int(task.interval_minutes or 360)))


def _managed_scan_binding(script: Script, binding_id: int | None) -> int | None:
    bindings = [binding_id] if binding_id else script.binding_ids or []
    if len(bindings) == 1 and script.inherit_global and MEDIA_SCAN_MARKER in script.code:
        return bindings[0]
    return None


def _managed_scan_source(script: Script, binding_id: int | None) -> int | str | None:
    return _public_douyin_target(script.code, script.start_url, script.inherit_global) or _managed_scan_binding(script, binding_id)


def _deep_scan_interval(task: MediaScheduleTask, *, stagger: bool = False) -> timedelta:
    return timedelta(days=task.deep_scan_interval_days, hours=task.id % 24 if stagger else 0)


def _next_deep_scan_at(
    task: MediaScheduleTask, script: Script | None, now: datetime
) -> datetime | None:
    if not task.enabled or not task.deep_scan_enabled or script is None:
        return None
    source = _managed_scan_source(script, task.binding_id)
    if source is None:
        return None
    try:
        next_run = max(task.next_run_at or _compute_next_run(task, now) or now, now)
        state = task.collection_state or {}
        cutoff = (
            datetime.fromisoformat(state["deep_after"])
            if state.get("source", state.get("binding_id")) == source and state.get("deep_after")
            else next_run + _deep_scan_interval(task, stagger=True)
        )
        if cutoff <= next_run:
            return next_run
        if task.schedule_type == "cron":
            return next_cron_time(task.cron_expr, cutoff - timedelta(microseconds=1))
        interval = timedelta(minutes=max(1, int(task.interval_minutes or 360)))
        periods, remainder = divmod(cutoff - next_run, interval)
        return next_run + (periods + bool(remainder)) * interval
    except ValueError:
        return None


async def schedule_outputs(
    db: AsyncSession, tasks: list[MediaScheduleTask]
) -> list[MediaScheduleOut]:
    if not tasks:
        return []
    scripts = {
        script.id: script for script in await db.scalars(
            select(Script).where(Script.id.in_({task.script_id for task in tasks}))
        )
    }
    execution_ids = {task.last_execution_id for task in tasks if task.last_execution_id}
    execution_status = {
        execution_id: status for execution_id, status in (
            await db.execute(
                select(Execution.id, Execution.status).where(Execution.id.in_(execution_ids))
            )
        ).all()
    } if execution_ids else {}
    now = datetime.now()
    return [
        MediaScheduleOut.model_validate(task).model_copy(
            update={
                "next_deep_scan_at": _next_deep_scan_at(task, scripts.get(task.script_id), now),
                "supports_deep_scan": task.script_id in scripts and _managed_scan_source(
                    scripts[task.script_id], task.binding_id
                ) is not None,
                # 以最近一次执行的实际状态为准，避免任务一直显示触发时的 pending。
                "last_status": execution_status.get(task.last_execution_id) or task.last_status,
            }
        )
        for task in tasks
    ]


async def list_schedules(
    db: AsyncSession, workspace_id: int | None = None
) -> list[MediaScheduleTask]:
    stmt = select(MediaScheduleTask).order_by(MediaScheduleTask.id.desc())
    if workspace_id is not None:
        stmt = stmt.where(MediaScheduleTask.workspace_id == workspace_id)
    return list((await db.execute(stmt)).scalars())


async def get_schedule(db: AsyncSession, task_id: int) -> MediaScheduleTask | None:
    return await db.get(MediaScheduleTask, task_id)


async def create_schedule(db: AsyncSession, payload: dict) -> MediaScheduleTask:
    data = await _validate_schedule(db, payload)
    task = MediaScheduleTask(**data)
    task.last_status = ""
    task.next_run_at = _compute_next_run(task)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


async def update_schedule(
    db: AsyncSession, task: MediaScheduleTask, payload: dict
) -> MediaScheduleTask:
    data = await _validate_schedule(db, payload)
    timing_changed = any(getattr(task, field) != data[field] for field in (
        "enabled", "schedule_type", "interval_minutes", "cron_expr",
    ))
    interval_changed = task.deep_scan_interval_days != data["deep_scan_interval_days"]
    if task.script_id != data["script_id"] or task.binding_id != data["binding_id"]:
        task.collection_state = None
    elif task.collection_state and task.inputs != data["inputs"]:
        script = await db.get(Script, task.script_id)
        try:
            old_inputs = _schedule_inputs(script, task.inputs or {})
        except ValueError:
            old_inputs = None
        if old_inputs != data["inputs"]:
            task.collection_state = None
    for key, value in data.items():
        setattr(task, key, value)
    if timing_changed or task.enabled and task.next_run_at is None:
        task.next_run_at = _compute_next_run(task)
    if interval_changed:
        script = await db.get(Script, task.script_id)
        source = _managed_scan_source(script, task.binding_id) if script is not None else None
        if source is not None:
            state = dict(task.collection_state or {})
            if state.get("source", state.get("binding_id")) != source:
                state = {"source": source}
            baseline = datetime.fromisoformat(state["last_deep_completed_at"]) if state.get("last_deep_completed_at") else datetime.now()
            state["deep_after"] = (baseline + _deep_scan_interval(task)).isoformat()
            task.collection_state = state
    await db.commit()
    await db.refresh(task)
    return task


async def delete_schedule(db: AsyncSession, task: MediaScheduleTask) -> None:
    await db.execute(delete(MediaTaskRun).where(MediaTaskRun.task_id == task.id))
    await db.delete(task)
    await db.commit()


def _clone_script_for_binding(script: Script, binding_id: int | None) -> Script:
    """定时任务指定账号绑定时，用同内容脚本副本替换 binding_ids 提交执行快照。"""
    if not binding_id:
        return script
    return Script(
        id=script.id,
        workspace_id=script.workspace_id,
        name=script.name,
        description=script.description,
        start_url=script.start_url,
        inputs=script.inputs,
        outputs=script.outputs,
        code=script.code,
        inherit_global=script.inherit_global,
        binding_ids=[int(binding_id)],
        run_mode=script.run_mode,
    )


async def _plan_media_scan(
    db: AsyncSession, task: MediaScheduleTask, script: Script, inputs: dict,
    now: datetime, *, force_deep: bool = False,
) -> dict:
    """Freeze the known-work boundary until the schedule successfully finishes a scan."""
    state = dict(task.collection_state or {})
    source = _managed_scan_source(script, task.binding_id)
    if source is None:
        return {}
    if state.get("source", state.get("binding_id")) != source:
        state = {"source": source, "deep_after": (now + _deep_scan_interval(task, stagger=True)).isoformat()}
    scheduled_deep = task.deep_scan_enabled and datetime.fromisoformat(state["deep_after"]) <= now
    mode = "deep" if force_deep or scheduled_deep else "incremental"
    scan = dict(state.get(mode) or {})
    cutoff = datetime.fromisoformat(scan["cutoff"]) if scan.get("cutoff") else now
    base_limit = max(1, int(inputs.get("max_pages") or 10))
    if mode == "deep" and isinstance(source, str):
        # Public feeds load progressively; use more of the configured action budget.
        base_limit = max(base_limit, min(35, settings.collection_policy().max_requests))
    ceiling = max(base_limit, 20 if task.platform == "bilibili_creator" else 40)
    page_limit = min(ceiling, base_limit + int(scan.get("extra_pages") or 0))
    public_deep = force_deep and isinstance(source, str)
    if public_deep:
        page_limit = PUBLIC_DEEP_ACTION_LIMIT
    known_ids = []
    if mode == "incremental":
        if isinstance(source, str):
            account = await _public_douyin_account(db, source)
        else:
            account = await db.scalar(select(MediaAccount).where(MediaAccount.binding_id == source))
        if account is None and isinstance(source, int) and task.platform:
            candidates = await db.scalars(select(MediaAccount).where(
                MediaAccount.platform.in_(_media_platforms(task.platform))
            ))
            account = next((candidate for candidate in candidates
                            if source in (candidate.extra or {}).get("source_binding_ids", [])), None)
        if account is not None:
            known_ids = list(await db.scalars(
                select(MediaWork.work_id).where(
                    MediaWork.media_account_id == account.id, MediaWork.first_collected_at < cutoff,
                ).order_by(MediaWork.publish_at.desc(), MediaWork.id.desc()).limit(500)
            ))
    state[mode] = {**scan, "cutoff": cutoff.isoformat()}
    if mode == "deep" and not force_deep:
        # Keep frequent runs available while a failed or partial deep sweep is pending.
        state["deep_after"] = (now + timedelta(days=1)).isoformat()
    task.collection_state = state
    return {
        "task_id": task.id, "source": source, "mode": mode,
        "cutoff": cutoff.isoformat(), "known_ids": known_ids,
        "page_limit": page_limit, "base_limit": base_limit, "ceiling": ceiling,
        "resume": scan.get("resume", {}),
        **(
            {"public_deep": True, "max_seconds": PUBLIC_DEEP_TIMEOUT - 20} if public_deep
            else {"max_seconds": max(1, settings.script_execution_timeout - 10)} if isinstance(source, str)
            else {}
        ),
    }


async def ingest_scheduled_execution(db: AsyncSession, execution: Execution) -> None:
    result = await ingest_execution(db, execution, commit=False)
    options = (execution.script_snapshot or {}).get("media_scan")
    report = (execution.outputs or {}).get("_media_scan")
    task = None
    if options:
        task = await db.get(MediaScheduleTask, options.get("task_id"), with_for_update=True)
        if task is not None and task.last_execution_id == execution.id:
            task.last_status = execution.status
    if options and isinstance(report, dict) and result["account"] is not None and task is not None:
        state = dict(task.collection_state or {})
        mode = options["mode"]
        scan = state.get(mode) or {}
        if (
            state.get("source", state.get("binding_id")) == options.get("source", options.get("binding_id"))
            and scan.get("cutoff") == options["cutoff"]
        ):
            if report.get("complete") is True:
                state.pop(mode, None)
                if mode == "deep":
                    completed_at = execution.finished_at or datetime.now()
                    state["last_deep_completed_at"] = completed_at.isoformat()
                    state["deep_after"] = (completed_at + _deep_scan_interval(task)).isoformat()
            else:
                state[mode] = {**scan, "extra_pages": min(
                    options["ceiling"] - options["base_limit"],
                    options["page_limit"] - options["base_limit"] + 5,
                )}
                if mode == "deep" and isinstance(report.get("resume"), dict):
                    state[mode]["resume"] = {
                        key: value for key, value in report["resume"].items()
                        if key in ("archives", "opus") and (value is None or type(value) is int and value > 0)
                    }
            state["last_mode"] = mode
            state["last_complete"] = report.get("complete") is True
            task.collection_state = state
    await db.commit()


async def trigger_schedule(
    db: AsyncSession, task: MediaScheduleTask, trigger: str = "schedule", *, force_deep: bool = False
) -> MediaTaskRun:
    """触发一次定时任务：提交脚本执行并记录运行。"""
    now = datetime.now()
    run = MediaTaskRun(task_id=task.id, trigger=trigger, status="pending", started_at=now)
    error = ""
    execution: Execution | None = None
    script = await db.get(Script, task.script_id)
    if force_deep:
        if script is None or _managed_scan_source(script, task.binding_id) is None:
            raise MediaError("当前采集脚本不支持历史深扫")
        if task.last_execution_id is not None:
            status = await db.scalar(select(Execution.status).where(Execution.id == task.last_execution_id))
            if status in ("pending", "running"):
                raise MediaError("此任务正在运行，请等待本次执行结束", 409)
    if script is None:
        error = "采集脚本不存在（可能已被删除）"
    else:
        try:
            inputs = _schedule_inputs(script, task.inputs or {})
            script_for_run = _clone_script_for_binding(script, task.binding_id)
            options = {}
            if trigger == "schedule" or force_deep:
                options = await _plan_media_scan(db, task, script_for_run, inputs, now, force_deep=force_deep)

            def attach_scan(execution: Execution) -> None:
                execution.script_snapshot = {**execution.script_snapshot, "media_scan": options}

            execution = await start_script_execution(
                db,
                script_for_run,
                mode="manual",
                inputs=inputs,
                **({"on_created": attach_scan} if options else {}),
            )
            run.execution_id = execution.id
        except QueueUnavailableError:
            error = "执行队列不可用，请确认 Redis 与执行 worker 已启动"
        except ValueError as exc:
            error = f"参数校验失败：{exc}"
        except Exception as exc:  # noqa: BLE001
            error = f"提交失败：{exc}"
    if error:
        run.status = "failed"
        run.error = error
        run.finished_at = datetime.now()
    db.add(run)
    task.last_run_at = now
    task.last_status = error and "failed" or "pending"
    task.last_error = error
    if execution is not None:
        task.last_execution_id = execution.id
    # 手动触发不改变周期计划；定时触发按本次时间计算下一次
    if trigger == "schedule" or task.next_run_at is None:
        try:
            task.next_run_at = _compute_next_run(task, now)
        except MediaError:
            task.next_run_at = None
    await db.commit()
    await db.refresh(run)
    await db.refresh(task)
    return run


async def list_task_runs(
    db: AsyncSession, task_id: int | None = None, skip: int = 0, limit: int = 20
) -> dict:
    stmt = (
        select(MediaTaskRun, Execution.status, Execution.finished_at)
        .outerjoin(Execution, Execution.id == MediaTaskRun.execution_id)
        .order_by(MediaTaskRun.id.desc())
    )
    count_stmt = select(func.count(MediaTaskRun.id))
    if task_id is not None:
        stmt = stmt.where(MediaTaskRun.task_id == task_id)
        count_stmt = count_stmt.where(MediaTaskRun.task_id == task_id)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (await db.execute(stmt.offset(skip).limit(limit))).all()
    items = []
    for run, exec_status, exec_finished in rows:
        status = run.status
        if exec_status:
            status = exec_status
        items.append(
            {
                "id": run.id,
                "task_id": run.task_id,
                "execution_id": run.execution_id,
                "trigger": run.trigger,
                "status": status,
                "error": run.error,
                "started_at": run.started_at,
                "finished_at": run.finished_at or exec_finished,
                "execution_status": exec_status,
                "execution_finished_at": exec_finished,
            }
        )
    return {"items": items, "total": total}


# ---------------- 定时采集循环 ----------------

_scheduler_task: asyncio.Task | None = None
_scheduler_lock = asyncio.Lock()


async def run_due_schedules() -> list[int]:
    """检查到期任务并触发（单进程内互斥，避免同一任务重复触发）。"""
    if _scheduler_lock.locked():
        return []
    async with _scheduler_lock:
        triggered: list[int] = []
        async with AsyncSessionLocal() as db:
            now = datetime.now()
            tasks = list(
                (
                    await db.execute(
                        select(MediaScheduleTask)
                        .where(MediaScheduleTask.enabled.is_(True))
                        .order_by(MediaScheduleTask.id)
                    )
                ).scalars()
            )
            for task in tasks:
                if task.next_run_at is None:
                    try:
                        task.next_run_at = _compute_next_run(task, now)
                    except MediaError:
                        task.enabled = False
                        task.last_error = "cron 表达式无效，已停用"
                    await db.commit()
                    continue
                if task.next_run_at > now:
                    continue
                if task.last_execution_id is not None:
                    current_status = await db.scalar(select(Execution.status).where(Execution.id == task.last_execution_id))
                    if current_status in ("pending", "running"):
                        continue
                try:
                    run = await trigger_schedule(db, task, trigger="schedule")
                    triggered.append(run.id)
                except Exception:  # noqa: BLE001
                    await db.rollback()
        return triggered


async def _scheduler_loop() -> None:
    while True:
        try:
            await run_due_schedules()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(SCHEDULE_POLL_SECONDS)


def start_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_scheduler_loop())


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is not None:
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except (asyncio.CancelledError, Exception):
            pass
        _scheduler_task = None


# ---------------- 数据看板 ----------------


DEFAULT_DASHBOARD_WIDGETS: list[dict] = [
    {"id": "w-works", "type": "stat", "title": "作品总数", "span": 3, "config": {"metric": "works"}},
    {"id": "w-accounts", "type": "stat", "title": "媒体账号", "span": 3, "config": {"metric": "accounts"}},
    {"id": "w-play", "type": "stat", "title": "累计播放", "span": 3, "config": {"metric": "play_count"}},
    {"id": "w-engagement", "type": "stat", "title": "累计互动", "span": 3, "config": {"metric": "engagement"}},
    {"id": "w-platform", "type": "bar", "title": "各平台作品与播放分布", "span": 6, "config": {"dataset": "platforms", "value": "play_count"}},
    {"id": "w-types", "type": "bar", "title": "作品类型分布", "span": 6, "config": {"dataset": "media_types", "value": "works"}},
    {"id": "w-trend", "type": "line", "title": "近 30 天作品发布趋势", "span": 12, "config": {"dataset": "trend", "days": 30}},
    {"id": "w-top", "type": "ranking", "title": "播放量 TOP 作品", "span": 6, "config": {"dataset": "top_works", "metric": "play_count", "limit": 8}},
    {"id": "w-recent", "type": "recent", "title": "最近发布作品", "span": 6, "config": {"dataset": "recent_works", "limit": 8}},
    {"id": "w-account-rank", "type": "accounts", "title": "账号数据对比", "span": 12, "config": {"dataset": "accounts", "limit": 8}},
]


async def ensure_default_dashboard(db: AsyncSession) -> MediaDashboard:
    row = (
        await db.execute(
            select(MediaDashboard).where(MediaDashboard.is_default.is_(True)).order_by(MediaDashboard.id)
        )
    ).scalars().first()
    if row is not None:
        return row
    any_row = (await db.execute(select(MediaDashboard).order_by(MediaDashboard.id))).scalars().first()
    if any_row is not None:
        any_row.is_default = True
        await db.commit()
        await db.refresh(any_row)
        return any_row
    row = MediaDashboard(
        name="默认看板",
        description="媒体账号与作品数据总览：统计、趋势与排行",
        is_default=True,
        widgets=[dict(w) for w in DEFAULT_DASHBOARD_WIDGETS],
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def list_dashboards(db: AsyncSession) -> list[MediaDashboard]:
    await ensure_default_dashboard(db)
    rows = list(
        (
            await db.execute(
                select(MediaDashboard).order_by(
                    MediaDashboard.is_default.desc(), MediaDashboard.id
                )
            )
        ).scalars()
    )
    return rows


async def get_dashboard(db: AsyncSession, dashboard_id: int) -> MediaDashboard | None:
    return await db.get(MediaDashboard, dashboard_id)


def _validate_widgets(widgets: list[dict]) -> list[dict]:
    if len(widgets) > 24:
        raise MediaError("看板组件最多 24 个")
    seen: set[str] = set()
    cleaned = []
    for widget in widgets:
        wid = str(widget.get("id") or "").strip()
        if not wid:
            raise MediaError("组件 ID 不能为空")
        if wid in seen:
            raise MediaError(f"组件 ID 重复：{wid}")
        seen.add(wid)
        cleaned.append(widget)
    return cleaned


async def create_dashboard(
    db: AsyncSession, payload: dict, *, is_default: bool = False
) -> MediaDashboard:
    await ensure_default_dashboard(db)
    data = dict(payload)
    data["widgets"] = _validate_widgets(data.get("widgets") or [])
    if is_default:
        await db.execute(update(MediaDashboard).values(is_default=False))
    row = MediaDashboard(is_default=is_default, **data)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def update_dashboard(
    db: AsyncSession, row: MediaDashboard, payload: dict
) -> MediaDashboard:
    data = dict(payload)
    if "widgets" in data:
        data["widgets"] = _validate_widgets(data["widgets"] or [])
    for key, value in data.items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    return row


async def duplicate_dashboard(
    db: AsyncSession, source: MediaDashboard, name: str
) -> MediaDashboard:
    name = name.strip()
    if not name:
        raise MediaError("看板名称不能为空")
    row = MediaDashboard(
        name=name,
        description=source.description,
        is_default=False,
        widgets=[dict(w) for w in (source.widgets or [])],
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def set_default_dashboard(db: AsyncSession, row: MediaDashboard) -> MediaDashboard:
    await db.execute(update(MediaDashboard).values(is_default=False))
    row.is_default = True
    await db.commit()
    await db.refresh(row)
    return row


async def delete_dashboard(db: AsyncSession, row: MediaDashboard) -> None:
    if row.is_default:
        raise MediaError("默认看板不可删除，请先将其他看板设为默认")
    await db.delete(row)
    await db.commit()
    await ensure_default_dashboard(db)


# ---------------- 看板统计聚合 ----------------


def _day_key(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else ""


async def get_analytics(
    db: AsyncSession,
    *,
    platform: str | None = None,
    media_account_id: int | None = None,
    days: int = 30,
) -> dict:
    await sync_accounts_from_bindings(db)
    days = max(1, min(int(days or 30), 365))

    account_stmt = select(MediaAccount)
    if platform:
        account_stmt = account_stmt.where(MediaAccount.platform.in_(_media_platforms(platform)))
    if media_account_id:
        account_stmt = account_stmt.where(MediaAccount.id == media_account_id)
    accounts = list(
        (
            await db.execute(
                account_stmt.order_by(MediaAccount.total_play_count.desc(), MediaAccount.id)
            )
        ).scalars()
    )
    account_ids = [a.id for a in accounts]

    work_conditions = []
    if platform:
        work_conditions.append(MediaWork.platform.in_(_media_platforms(platform)))
    if media_account_id:
        work_conditions.append(MediaWork.media_account_id == media_account_id)
    stmt = select(MediaWork)
    for cond in work_conditions:
        stmt = stmt.where(cond)
    works: list[MediaWork] = list((await db.execute(stmt)).scalars())

    now = datetime.now()
    works_count = len(works)
    total_play = sum(w.play_count for w in works)
    total_digg = sum(w.digg_count for w in works)
    total_comment = sum(w.comment_count for w in works)
    total_share = sum(w.share_count for w in works)
    total_collect = sum(w.collect_count for w in works)
    engagement = total_digg + total_comment + total_share + total_collect
    dates = [w.publish_at for w in works if w.publish_at]
    totals = {
        "accounts": len(accounts),
        "works": works_count,
        "play_count": total_play,
        "digg_count": total_digg,
        "comment_count": total_comment,
        "share_count": total_share,
        "collect_count": total_collect,
        "engagement": engagement,
        "avg_play_count": round(total_play / works_count, 1) if works_count else 0,
        "avg_engagement": round(engagement / works_count, 1) if works_count else 0,
        "latest_publish_at": max(dates).isoformat() if dates else None,
        "follower_count": sum(a.follower_count or 0 for a in accounts),
    }

    # 平台分布
    platform_map: dict[str, dict] = {}
    for account in accounts:
        entry = platform_map.setdefault(
            account.platform,
            {
                "platform": account.platform,
                "platform_name": account.platform_name or _platform_label(account.platform),
                "accounts": 0,
                "works": 0,
                "play_count": 0,
                "digg_count": 0,
                "engagement": 0,
            },
        )
        entry["accounts"] += 1
    for work in works:
        entry = platform_map.setdefault(
            work.platform,
            {
                "platform": work.platform,
                "platform_name": work.platform_name or _platform_label(work.platform),
                "accounts": 0,
                "works": 0,
                "play_count": 0,
                "digg_count": 0,
                "engagement": 0,
            },
        )
        entry["works"] += 1
        entry["play_count"] += work.play_count
        entry["digg_count"] += work.digg_count
        entry["engagement"] += (
            work.digg_count + work.comment_count + work.share_count + work.collect_count
        )
    platforms = sorted(platform_map.values(), key=lambda x: x["play_count"], reverse=True)

    account_stats = [
        {
            "id": a.id,
            "binding_id": a.binding_id,
            "platform": a.platform,
            "platform_name": a.platform_name or _platform_label(a.platform),
            "account_id": a.account_id,
            "account_name": a.account_name or a.account_id or f"账号 #{a.id}",
            "works": a.works_count,
            "claimed_works_count": a.claimed_works_count,
            "play_count": a.total_play_count,
            "digg_count": a.total_digg_count,
            "comment_count": a.total_comment_count,
            "share_count": a.total_share_count,
            "collect_count": a.total_collect_count,
            "engagement": a.total_digg_count
            + a.total_comment_count
            + a.total_share_count
            + a.total_collect_count,
            "avg_play_count": round(a.total_play_count / a.works_count, 1) if a.works_count else 0,
            "follower_count": a.follower_count,
            "latest_collection_at": a.latest_collection_at.isoformat() if a.latest_collection_at else None,
        }
        for a in accounts
    ]

    # 作品类型分布
    type_map: dict[str, dict] = {}
    for work in works:
        key = work.media_type or "未知"
        entry = type_map.setdefault(
            key,
            {"media_type": key, "works": 0, "play_count": 0, "engagement": 0},
        )
        entry["works"] += 1
        entry["play_count"] += work.play_count
        entry["engagement"] += (
            work.digg_count + work.comment_count + work.share_count + work.collect_count
        )
    media_types = sorted(type_map.values(), key=lambda x: x["works"], reverse=True)

    # 近 N 天发布趋势（按发布时间日聚合）
    start_day = (now - timedelta(days=days - 1)).date()
    trend_map: dict[str, dict] = {
        (start_day + timedelta(days=i)).isoformat(): {
            "date": (start_day + timedelta(days=i)).isoformat(),
            "works": 0,
            "play_count": 0,
            "engagement": 0,
        }
        for i in range(days)
    }
    for work in works:
        if work.publish_at is None:
            continue
        key = work.publish_at.date().isoformat()
        if key in trend_map:
            trend_map[key]["works"] += 1
            trend_map[key]["play_count"] += work.play_count
            trend_map[key]["engagement"] += (
                work.digg_count + work.comment_count + work.share_count + work.collect_count
            )
    trend = list(trend_map.values())

    def work_brief(work: MediaWork) -> dict:
        return {
            "id": work.id,
            "media_account_id": work.media_account_id,
            "platform": work.platform,
            "platform_name": work.platform_name or _platform_label(work.platform),
            "account_name": work.account_name,
            "work_id": work.work_id,
            "cover_url": work.cover_url,
            "title": work.title,
            "media_type": work.media_type,
            "publish_at": work.publish_at.isoformat() if work.publish_at else None,
            "url": work.url,
            "duration_seconds": work.duration_seconds,
            "play_count": work.play_count,
            "digg_count": work.digg_count,
            "comment_count": work.comment_count,
            "share_count": work.share_count,
            "collect_count": work.collect_count,
            "engagement": work.digg_count + work.comment_count + work.share_count + work.collect_count,
            "last_collected_at": work.last_collected_at.isoformat() if work.last_collected_at else None,
        }

    top_works = [
        work_brief(w) for w in sorted(works, key=lambda w: (w.play_count, w.digg_count), reverse=True)[:10]
    ]
    recent_works = [
        work_brief(w)
        for w in sorted(
            works,
            key=lambda w: (
                w.publish_at or w.last_collected_at or w.created_at,
                w.id,
            ),
            reverse=True,
        )[:10]
    ]

    # 定时任务概览
    schedule_tasks = list((await db.execute(select(MediaScheduleTask))).scalars())
    schedule = {
        "total": len(schedule_tasks),
        "enabled": sum(1 for t in schedule_tasks if t.enabled),
        "failed": sum(1 for t in schedule_tasks if t.last_status == "failed"),
        "last_run_at": max(
            (t.last_run_at for t in schedule_tasks if t.last_run_at), default=None
        ).isoformat()
        if any(t.last_run_at for t in schedule_tasks)
        else None,
        "next_run_at": min(
            (t.next_run_at for t in schedule_tasks if t.enabled and t.next_run_at),
            default=None,
        ).isoformat()
        if any(t.enabled and t.next_run_at for t in schedule_tasks)
        else None,
    }

    return {
        "totals": totals,
        "platforms": platforms,
        "accounts": account_stats,
        "media_types": media_types,
        "trend": trend,
        "top_works": top_works,
        "recent_works": recent_works,
        "schedule": schedule,
        "filters": {
            "platform": platform or "",
            "media_account_id": media_account_id,
            "days": days,
        },
    }


# ---------------- 采集脚本模板 ----------------

_TEMPLATE_DOUYIN = '''import asyncio
from app.engine.media_cover import work_cover_url
from app.engine.media_scan import MediaScan
import json
from datetime import datetime

# 抖音创作者中心 - 账号作品数据采集
# 依赖：已绑定「抖音创作者平台」账号（脚本编辑页「使用账号绑定」选择对应绑定）
max_pages = int(INPUTS.get("max_pages") or 10)
scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
max_pages = scan.page_limit
WORK_URL = "https://creator.douyin.com/creator-micro/content/manage"

captured = []

async def capture(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    if isinstance(data, dict) and isinstance(data.get("aweme_list"), list):
        captured.append(data)

def on_response(resp):
    if "janus/douyin/creator/pc/work_list" in resp.url and resp.status == 200:
        asyncio.get_running_loop().create_task(capture(resp))

page.on("response", on_response)
await page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60000)

for _ in range(60):
    if captured:
        break
    await page.wait_for_timeout(500)
print("[works] 初始化响应", len(captured))
if not captured:
    raise Exception("未获取到作品列表接口响应，请确认账号登录态有效或平台页面是否改版")

def scroll_bottom_js():
    return """() => {
      const els = [...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 200 && e.clientHeight > 300);
      const el = els[0];
      if (el) { el.scrollTop = el.scrollHeight; return true; }
      window.scrollTo(0, document.body.scrollHeight);
      return false;
    }"""

parsed = 0
items_by_id = {}
total_count = None

async def collect_new():
    nonlocal parsed, total_count
    while parsed < len(captured):
        data = captured[parsed]
        parsed += 1
        if total_count is None and data.get("total") is not None:
            total_count = data.get("total")
        for a in data.get("aweme_list") or []:
            aid = str(a.get("aweme_id") or a.get("item_id") or "")
            if not aid:
                continue
            author = a.get("author") or {}
            stats = a.get("statistics") or {}
            images = a.get("images") or []
            video = a.get("video") or {}
            create_ts = a.get("create_time")
            create_time = (
                datetime.fromtimestamp(create_ts).strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(create_ts, (int, float)) and create_ts > 0
                else ""
            )
            if a.get("aweme_type") == 4 or video:
                media_type = "视频"
            elif images:
                media_type = "图文"
            else:
                media_type = "其他"
            duration = a.get("duration") or 0
            items_by_id[aid] = {
                "aweme_id": aid,
                "cover_url": work_cover_url(a),
                "title": (a.get("item_title") or a.get("desc") or "").strip(),
                "desc": (a.get("desc") or "").strip(),
                "media_type": media_type,
                "duration_seconds": round(duration / 1000, 1) if duration else 0,
                "image_count": len(images),
                "create_time": create_time,
                "create_timestamp": create_ts or 0,
                "author_name": author.get("nickname", ""),
                "author_id": str(author.get("uid") or ""),
                "play_count": stats.get("play_count"),
                "digg_count": stats.get("digg_count"),
                "comment_count": stats.get("comment_count"),
                "share_count": stats.get("share_count"),
                "collect_count": stats.get("collect_count"),
                "share_url": (a.get("share_info") or {}).get("share_url") or a.get("share_url") or "",
            }

def check_pages(groups):
    for payload in groups:
        records = []
        for raw in payload.get("aweme_list") or []:
            key = str(raw.get("aweme_id") or raw.get("item_id") or "")
            records.append((key, items_by_id.get(key, {}).get("create_time", "")))
        if scan.page(records):
            return True
    return False

await collect_new()
stopped = check_pages(captured)
pages_loaded = len(captured)
while pages_loaded < max_pages and not stopped:
    last = captured[-1] if captured else {}
    if not last.get("has_more"):
        break
    before = len(captured)
    await COLLECT.before_action(page)
    await page.evaluate(scroll_bottom_js())
    for _ in range(16):
        if len(captured) > before:
            break
        await page.wait_for_timeout(500)
    if len(captured) == before:
        break
    await collect_new()
    stopped = check_pages(captured[before:])
    pages_loaded = len(captured)
    print(f"[works] 第 {pages_loaded} 页，累计 {len(items_by_id)} 条")

items = sorted(items_by_id.values(), key=lambda x: x.get("create_timestamp") or 0, reverse=True)
for it in items:
    it.pop("create_timestamp", None)
OUTPUTS["_media_scan"] = scan.result(bool(captured) and captured[-1].get("has_more") in (False, 0))
OUTPUTS["items"] = items
OUTPUTS["total"] = len(items)
OUTPUTS["account_total"] = total_count
OUTPUTS["account_name"] = items[0]["author_name"] if items else ""
author_ids = {item["author_id"] for item in items if item["author_id"]}
if len(author_ids) == 1:
    OUTPUTS["account_id"] = next(iter(author_ids))
print(f"[works] 完成：共采集 {len(items)} 条作品")
'''

_TEMPLATE_GENERIC = '''import asyncio
from app.engine.media_cover import work_cover_url
import json
from datetime import datetime

# 通用媒体作品采集模板（按平台页面接口调整 URL 匹配与字段名）
# 1. 确认已绑定对应平台账号，并在脚本编辑页「使用账号绑定」中选中；
# 2. 打开平台创作中心作品管理页，按 F12 抓包找到返回作品列表的接口；
# 3. 将下方 RESPONSE_KEYWORD 与 WORK_LIST_KEY 改为实际值，再按页面接口字段调整映射。

max_pages = int(INPUTS.get("max_pages") or 5)
PAGE_URL = START_URL or INPUTS.get("page_url") or "https://example.com/creator/works"
RESPONSE_KEYWORD = "/works/list"      # 作品列表接口 URL 关键字
WORK_LIST_KEY = "items"               # 响应 JSON 中作品数组的字段名

captured = []

async def capture(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    if isinstance(data, dict) and isinstance(data.get(WORK_LIST_KEY), list):
        captured.append(data)

def on_response(resp):
    if RESPONSE_KEYWORD in resp.url and resp.status == 200:
        asyncio.get_running_loop().create_task(capture(resp))

page.on("response", on_response)
await page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=60000)

for _ in range(40):
    if captured:
        break
    await page.wait_for_timeout(500)
if not captured:
    raise Exception("未获取到作品列表接口响应：请检查登录态、接口 URL 关键字与响应字段名")

items = []
seen = set()
for data in captured[:max_pages]:
    for raw in data.get(WORK_LIST_KEY) or []:
        work_id = str(raw.get("id") or raw.get("work_id") or raw.get("aweme_id") or raw.get("note_id") or "")
        if not work_id or work_id in seen:
            continue
        seen.add(work_id)
        # 按实际接口字段修改下方映射
        items.append({
            "work_id": work_id,
            "cover_url": work_cover_url(raw),
            "title": raw.get("title") or raw.get("desc") or "",
            "description": raw.get("desc") or raw.get("description") or "",
            "media_type": raw.get("media_type") or "视频",
            "duration_seconds": raw.get("duration_seconds") or 0,
            "image_count": raw.get("image_count") or 0,
            "create_time": raw.get("create_time") or raw.get("publish_time") or "",
            "url": raw.get("share_url") or raw.get("url") or "",
            "play_count": raw.get("play_count") or raw.get("read_count") or raw.get("view_count") or 0,
            "digg_count": raw.get("digg_count") or raw.get("like_count") or 0,
            "comment_count": raw.get("comment_count") or 0,
            "share_count": raw.get("share_count") or 0,
            "collect_count": raw.get("collect_count") or raw.get("favorite_count") or 0,
        })

OUTPUTS["items"] = items
OUTPUTS["total"] = len(items)
print(f"[works] 完成：共采集 {len(items)} 条作品")
'''

_TEMPLATE_DOUYIN_MAIN = '''import asyncio
from app.engine.media_cover import work_cover_url
from app.engine.media_scan import MediaScan
from datetime import datetime

# 抖音主站 - 登录账号作品数据采集
# 依赖：已绑定「抖音（主站）」账号（脚本编辑页「使用账号绑定」选择对应绑定）
max_pages = int(INPUTS.get("max_pages") or 10)
scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
max_pages = scan.page_limit
WORK_URL = "https://www.douyin.com/user/self"

captured = []
account = {}

async def capture_works(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    if isinstance(data, dict) and isinstance(data.get("aweme_list"), list):
        captured.append(data)

async def capture_account(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    user = data.get("user") if isinstance(data, dict) else None
    if not isinstance(user, dict) or not user.get("uid"):
        return
    avatar = (user.get("avatar_thumb") or {}).get("url_list") or []
    account.update({
        "account_id": str(user.get("uid") or ""),
        "account_name": user.get("nickname") or "",
        "avatar_url": avatar[0] if avatar else "",
        "bio": user.get("signature") or "",
        "follower_count": user.get("follower_count"),
        "following_count": user.get("following_count"),
        "account_total": user.get("aweme_count"),
    })

def on_response(resp):
    if resp.status != 200:
        return
    if "/aweme/v1/web/aweme/post/" in resp.url:
        asyncio.get_running_loop().create_task(capture_works(resp))
    elif "/aweme/v1/web/user/profile/self" in resp.url:
        asyncio.get_running_loop().create_task(capture_account(resp))

page.on("response", on_response)
await page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60000)

for _ in range(60):
    if captured and account:
        break
    await page.wait_for_timeout(500)
print("[works] 初始响应", len(captured), "账号资料", bool(account))

def scroll_bottom_js():
    return """() => {
      window.scrollTo(0, document.body.scrollHeight);
      const els = [...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 200 && e.clientHeight > 300);
      const el = els[els.length - 1];
      if (el) { el.scrollTop = el.scrollHeight; }
      return true;
    }"""

def pick_author(item):
    author = item.get("author") or {}
    return author

items_by_id = {}

def collect(captured_data):
    for data in captured_data:
        for a in data.get("aweme_list") or []:
            aid = str(a.get("aweme_id") or a.get("item_id") or "")
            if not aid or aid in items_by_id:
                continue
            author = pick_author(a)
            stats = a.get("statistics") or {}
            images = a.get("images") or []
            video = a.get("video") or {}
            create_ts = a.get("create_time")
            create_time = (
                datetime.fromtimestamp(create_ts).strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(create_ts, (int, float)) and create_ts > 0
                else ""
            )
            if a.get("aweme_type") == 4 or video:
                media_type = "视频"
            elif images:
                media_type = "图文"
            else:
                media_type = "其他"
            duration = a.get("duration") or 0
            items_by_id[aid] = {
                "aweme_id": aid,
                "cover_url": work_cover_url(a),
                "title": (a.get("item_title") or a.get("desc") or "").strip(),
                "desc": (a.get("desc") or "").strip(),
                "media_type": media_type,
                "duration_seconds": round(duration / 1000, 1) if duration else 0,
                "image_count": len(images),
                "create_time": create_time,
                "author_name": author.get("nickname", ""),
                "author_id": str(author.get("uid") or ""),
                "play_count": stats.get("play_count"),
                "digg_count": stats.get("digg_count"),
                "comment_count": stats.get("comment_count"),
                "share_count": stats.get("share_count"),
                "collect_count": stats.get("collect_count"),
                "share_url": (a.get("share_info") or {}).get("share_url") or a.get("share_url") or "",
            }

def check_pages(groups):
    for payload in groups:
        records = []
        for raw in payload.get("aweme_list") or []:
            key = str(raw.get("aweme_id") or raw.get("item_id") or "")
            records.append((key, items_by_id.get(key, {}).get("create_time", "")))
        if scan.page(records):
            return True
    return False

collect(captured)
stopped = check_pages(captured)
pages_loaded = len(captured)
while pages_loaded < max_pages and not stopped:
    last = captured[-1] if captured else {}
    if not last.get("has_more"):
        break
    before = len(captured)
    await COLLECT.before_action(page)
    await page.evaluate(scroll_bottom_js())
    for _ in range(16):
        if len(captured) > before:
            break
        await page.wait_for_timeout(500)
    if len(captured) == before:
        break
    collect(captured[pages_loaded:])
    stopped = check_pages(captured[before:])
    pages_loaded = len(captured)
    print(f"[works] 第 {pages_loaded} 页，累计 {len(items_by_id)} 条")

items = sorted(items_by_id.values(), key=lambda x: x.get("create_time") or "", reverse=True)
OUTPUTS["_media_scan"] = scan.result(bool(captured) and captured[-1].get("has_more") in (False, 0))
OUTPUTS["items"] = items
OUTPUTS["total"] = len(items)
if account:
    OUTPUTS["account"] = {
        key: account.get(key)
        for key in ("account_id", "account_name", "avatar_url", "bio", "follower_count", "following_count")
        if account.get(key) not in (None, "")
    }
    if account.get("account_total") is not None:
        OUTPUTS["account_total"] = account.get("account_total")
    if account.get("account_name"):
        OUTPUTS["account_name"] = account.get("account_name")
print(f"[works] 完成：共采集 {len(items)} 条作品")
'''

_TEMPLATE_BILIBILI = '''import asyncio
from app.engine.media_cover import work_cover_url
from app.engine.media_scan import MediaScan
from datetime import datetime

# 哔哩哔哩创作中心 - 投稿与图文数据采集
# 依赖：已绑定「哔哩哔哩创作中心」账号，并在脚本中指定该绑定
max_pages = int(INPUTS.get("max_pages") or 10)
scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
max_pages = scan.page_limit
opus_scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
resume = globals().get("MEDIA_SCAN", {}).get("resume", {}) if scan.mode == "deep" else {}
next_pages = dict(resume)
WORK_URL = "https://member.bilibili.com/platform/upload-manager/article"

account = {}

async def capture_account(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    payload = data.get("data") if isinstance(data, dict) else None
    if not isinstance(payload, dict) or not payload.get("isLogin"):
        return
    account.update({
        "account_id": str(payload.get("mid") or ""),
        "account_name": payload.get("uname") or "",
        "avatar_url": payload.get("face") or "",
        "bio": payload.get("sign") or "",
    })

async def capture_fans(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    payload = data.get("data") if isinstance(data, dict) else None
    if isinstance(payload, dict) and payload.get("follower") is not None:
        account["follower_count"] = payload.get("follower")
        account["following_count"] = payload.get("following")

def on_response(resp):
    if resp.status != 200:
        return
    if "/x/web-interface/nav" in resp.url:
        asyncio.get_running_loop().create_task(capture_account(resp))
    elif "/x/relation/stat" in resp.url:
        asyncio.get_running_loop().create_task(capture_fans(resp))

page.on("response", on_response)
await page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60000)
for _ in range(40):
    if account.get("account_id"):
        break
    await page.wait_for_timeout(500)
print("[works] 账号资料", account.get("account_name") or "未识别")

# 视频稿件列表接口（创作中心「视频管理」）；未发布/审核中/已发布都会返回
ARCHIVE_API = (
    "https://member.bilibili.com/x/web/archives"
    "?status=is_pubing,pubed,not_pubed&ps=30&pn={pn}&coop=1&interactive=1&client_type=1"
)
# 图文稿件列表接口（创作中心「图文管理」）
OPUS_API = (
    "https://api.bilibili.com/x/polymer/web-dynamic/v1/opus/creationlist"
    "?ps=30&pn={pn}&classification_type=0&creation_type=0"
)

async def fetch_json(url):
    return await COLLECT.fetch_json(url)

items = {}
claimed = {"total": 0}

async def read_archives():
    start = max(1, resume.get("archives", 1) - int(max_pages > 1))
    for pn in range(start, start + max_pages):
        data = await fetch_json(ARCHIVE_API.format(pn=pn))
        payload = data.get("data") or {}
        archives = payload.get("archives") or []
        page_info = payload.get("page") or {}
        if page_info.get("count") is not None:
            claimed["total"] = max(claimed["total"], int(page_info.get("count") or 0))
        if not archives:
            return data.get("code") == 0
        for raw in archives:
            bvid = str(raw.get("bvid") or raw.get("aid") or "")
            if not bvid or bvid in items:
                continue
            stat = raw.get("stat") or {}
            published_at = raw.get("pubtime") or raw.get("ctime")
            items[bvid] = {
                "work_id": bvid,
                "cover_url": work_cover_url(raw),
                "title": raw.get("title") or "",
                "description": raw.get("desc") or "",
                "media_type": "视频",
                "duration_seconds": raw.get("duration") or 0,
                "create_time": datetime.fromtimestamp(published_at).strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(published_at, (int, float)) and published_at > 0 else "",
                "url": f"https://www.bilibili.com/video/{bvid}" if bvid.startswith("BV") else "",
                "play_count": stat.get("view") or 0,
                "digg_count": stat.get("like") or 0,
                "comment_count": stat.get("reply") or 0,
                "share_count": stat.get("share") or 0,
                "collect_count": stat.get("favorite") or 0,
            }
        next_pages["archives"] = pn + 1
        print(f"[works] 视频管理第 {pn} 页，累计 {len(items)} 条")
        ids = [str(raw.get("bvid") or raw.get("aid") or "") for raw in archives]
        if scan.page((key, items.get(key, {}).get("create_time", "")) for key in ids):
            return True
        if len(archives) < 30:
            return True
    return False

async def read_opus():
    start = max(1, resume.get("opus", 1) - int(max_pages > 1))
    for pn in range(start, start + max_pages):
        data = await fetch_json(OPUS_API.format(pn=pn))
        payload = data.get("data") or {}
        opus_list = payload.get("items") or []
        if not opus_list:
            return data.get("code") == 0
        for raw in opus_list:
            basic = raw.get("basic") or {}
            oid = str(raw.get("id_str") or basic.get("comment_id_str") or raw.get("id") or "")
            if not oid or oid in items:
                continue
            modules = raw.get("modules") or []
            stat = (raw.get("stat") or {}).get("stat") if isinstance(raw.get("stat"), dict) else {}
            stat = stat or {}
            pub = ((raw.get("modules") or [{}])[-1] or {}).get("module_author") or {}
            published_ts = pub.get("pub_ts")
            items[oid] = {
                "work_id": oid,
                "cover_url": work_cover_url(raw),
                "title": basic.get("title") or "",
                "description": basic.get("summary") or basic.get("desc") or "",
                "media_type": "图文",
                "image_count": len(raw.get("draw") or []),
                "create_time": datetime.fromtimestamp(published_ts).strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(published_ts, (int, float)) and published_ts > 0 else "",
                "url": f"https://www.bilibili.com/opus/{oid}",
                "play_count": stat.get("play") or 0,
                "digg_count": stat.get("like") or 0,
                "comment_count": stat.get("comment") or 0,
                "share_count": stat.get("forward") or 0,
                "collect_count": stat.get("favorite") or 0,
            }
        next_pages["opus"] = pn + 1
        print(f"[works] 图文管理第 {pn} 页，累计 {len(items)} 条")
        ids = [
            str(raw.get("id_str") or (raw.get("basic") or {}).get("comment_id_str") or raw.get("id") or "")
            for raw in opus_list
        ]
        if opus_scan.page((key, items.get(key, {}).get("create_time", "")) for key in ids):
            return True
        if len(opus_list) < 30:
            return True
    return False

archives_complete = resume.get("archives", 1) is None or await read_archives()
opus_complete = resume.get("opus", 1) is None
try:
    if not opus_complete:
        opus_complete = await read_opus()
except Exception as exc:
    print("[works] 图文接口暂不可用，跳过：", exc)

result = sorted(items.values(), key=lambda x: x.get("create_time") or "", reverse=True)
if archives_complete:
    next_pages["archives"] = None
if opus_complete:
    next_pages["opus"] = None
OUTPUTS["_media_scan"] = {"complete": archives_complete and opus_complete, "resume": next_pages}
OUTPUTS["items"] = result
OUTPUTS["total"] = len(result)
if claimed["total"]:
    OUTPUTS["account_total"] = claimed["total"]
if account:
    OUTPUTS["account"] = {
        key: account.get(key)
        for key in ("account_id", "account_name", "avatar_url", "bio", "follower_count", "following_count")
        if account.get(key) not in (None, "")
    }
    if account.get("account_name"):
        OUTPUTS["account_name"] = account.get("account_name")
print(f"[works] 完成：共采集 {len(result)} 条投稿")
'''

_TEMPLATE_XHS = '''import asyncio
from app.engine.media_cover import work_cover_url
from app.engine.media_scan import MediaScan
from datetime import datetime

# 小红书创作服务平台 - 笔记数据采集
# 依赖：已绑定「小红书创作者平台」账号，并在脚本中指定该绑定
max_pages = int(INPUTS.get("max_pages") or 10)
scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
max_pages = scan.page_limit
WORK_URL = "https://creator.xiaohongshu.com/new/note-manager"

# 浏览器内请求带页面签名（x-s / x-t），接口需由页面自身发起，脚本只监听响应。
captured = []
account = {}

async def capture_notes(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    payload = data.get("data") if isinstance(data, dict) else None
    if isinstance(payload, dict) and isinstance(payload.get("notes"), list):
        captured.append(payload)

async def capture_account(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    payload = data.get("data") if isinstance(data, dict) else None
    if not isinstance(payload, dict) or not payload.get("red_num"):
        return
    account.update({
        "account_id": str(payload.get("userId") or payload.get("user_id") or ""),
        "account_name": payload.get("name") or "",
        "avatar_url": payload.get("avatar") or "",
        "bio": payload.get("personal_desc") or "",
        "follower_count": payload.get("fans_count"),
        "following_count": payload.get("follow_count"),
    })

def on_response(resp):
    if resp.status != 200:
        return
    if "api/galaxy/v2/creator/note/user/posted" in resp.url:
        asyncio.get_running_loop().create_task(capture_notes(resp))
    elif "api/galaxy/creator/home/personal_info" in resp.url:
        asyncio.get_running_loop().create_task(capture_account(resp))

page.on("response", on_response)
await page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60000)
for _ in range(40):
    if captured and account:
        break
    await page.wait_for_timeout(500)
print("[works] 初始响应", len(captured), "账号资料", bool(account))

# 账号名、粉丝等补充信息；该接口允许页面内直接请求
try:
    info = await page.evaluate("""async () => {
        const r = await fetch('https://creator.xiaohongshu.com/api/galaxy/creator/home/personal_info', {credentials: 'include'});
        return await r.json();
    }""")
    payload = info.get("data") if isinstance(info, dict) else None
    if isinstance(payload, dict) and payload.get("red_num") and not account.get("account_id"):
        account.update({
            "account_id": str(payload.get("userId") or payload.get("user_id") or ""),
            "account_name": payload.get("name") or "",
            "avatar_url": payload.get("avatar") or "",
            "bio": payload.get("personal_desc") or "",
            "follower_count": payload.get("fans_count"),
            "following_count": payload.get("follow_count"),
        })
except Exception as exc:
    print("[works] 账号资料接口不可用：", exc)

items_by_id = {}

def normalize(raw):
    note_id = str(raw.get("id") or raw.get("noteId") or raw.get("note_id") or "")
    if not note_id:
        return None
    interact = raw.get("interact_info") or raw.get("interactInfo") or {}
    ts = raw.get("time") or raw.get("publishTime") or raw.get("create_time")
    if isinstance(ts, str) and ts.isdigit():
        ts = int(ts)
    if isinstance(ts, (int, float)) and ts > 1e12:
        ts = ts / 1000
    create_time = (
        datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(ts, (int, float)) and ts > 0
        else ""
    )
    images = raw.get("images") or raw.get("image_list") or raw.get("imageList") or []
    note_type = raw.get("type") or raw.get("note_type") or ""
    return note_id, {
        "work_id": note_id,
        "cover_url": work_cover_url(raw),
        "title": raw.get("title") or raw.get("displayTitle") or raw.get("display_title") or "",
        "description": raw.get("desc") or raw.get("description") or "",
        "media_type": "图文" if note_type in ("normal", "图文") else ("视频" if note_type in ("video", "视频") else (note_type or "笔记")),
        "image_count": len(images),
        "create_time": create_time,
        "url": f"https://www.xiaohongshu.com/explore/{note_id}",
        "play_count": raw.get("view_count") or raw.get("viewCount") or interact.get("view_count") or interact.get("viewCount") or 0,
        "digg_count": raw.get("liked_count") or raw.get("likedCount") or interact.get("liked_count") or interact.get("likedCount") or 0,
        "comment_count": raw.get("comment_count") or raw.get("commentCount") or interact.get("comment_count") or interact.get("commentCount") or 0,
        "share_count": raw.get("share_count") or raw.get("shareCount") or interact.get("share_count") or interact.get("shareCount") or 0,
        "collect_count": raw.get("collected_count") or raw.get("collectedCount") or interact.get("collected_count") or interact.get("collectedCount") or 0,
    }

def collect(groups):
    for payload in groups:
        for raw in payload.get("notes") or []:
            if not isinstance(raw, dict):
                continue
            parsed = normalize(raw)
            if parsed is None:
                continue
            note_id, item = parsed
            items_by_id[note_id] = item

def check_pages(groups):
    for payload in groups:
        records = []
        for raw in payload.get("notes") or []:
            key = str(raw.get("id") or raw.get("noteId") or raw.get("note_id") or "")
            records.append((key, items_by_id.get(key, {}).get("create_time", "")))
        if scan.page(records):
            return True
    return False

collect(captured)
stopped = check_pages(captured)
total_claimed = None

# 翻页：滚动到底部触发下一页（页面按 page 参数增量加载）
while captured and len(captured) < max_pages and not stopped:
    last = captured[-1] if captured else {}
    page_no = last.get("page")
    if page_no is not None and int(page_no) < 0:
        break
    before = len(captured)
    await COLLECT.before_action(page)
    await page.evaluate("""() => {
        const els = [...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 200 && e.clientHeight > 300);
        const el = els[els.length - 1];
        if (el) el.scrollTop = el.scrollHeight;
        window.scrollTo(0, document.body.scrollHeight);
    }""")
    for _ in range(12):
        if len(captured) > before:
            break
        await page.wait_for_timeout(500)
    if len(captured) == before:
        break
    collect(captured[before:])
    stopped = check_pages(captured[before:])
    print(f"[works] 第 {len(captured)} 次加载，累计 {len(items_by_id)} 条")

items = sorted(items_by_id.values(), key=lambda x: x.get("create_time") or "", reverse=True)
last_page = captured[-1].get("page") if captured else None
OUTPUTS["_media_scan"] = scan.result(last_page is not None and int(last_page) < 0)
OUTPUTS["items"] = items
OUTPUTS["total"] = len(items)
if account:
    OUTPUTS["account"] = {
        key: account.get(key)
        for key in ("account_id", "account_name", "avatar_url", "bio", "follower_count", "following_count")
        if account.get(key) not in (None, "")
    }
    if account.get("account_name"):
        OUTPUTS["account_name"] = account.get("account_name")
print(f"[works] 完成：共采集 {len(items)} 条笔记")
'''

_TEMPLATE_WEIXIN = '''import asyncio
from app.engine.media_cover import work_cover_url
from app.engine.media_scan import MediaScan
from datetime import datetime
from urllib.parse import urlsplit

# 微信视频号助手 - 作品数据采集
# 依赖：已绑定「微信视频号助手」账号，并在脚本中指定该绑定
# 等待作品列表请求完成，只有跳转到登录页面时才提示重新扫码。
max_pages = int(INPUTS.get("max_pages") or 10)
scan = MediaScan(globals().get("MEDIA_SCAN", {}), max_pages)
max_pages = scan.page_limit
WORK_URL = "https://channels.weixin.qq.com/platform/post/list"

captured = []
account = {}
list_error = None

async def capture_posts(resp):
    nonlocal list_error
    try:
        data = await resp.json()
    except Exception:
        list_error = "作品列表接口未返回有效 JSON"
        return
    payload = data.get("data") if isinstance(data, dict) else None
    code = data.get("errCode") if isinstance(data, dict) else None
    if type(code) is int and code != 0:
        list_error = f"作品列表接口返回错误码 {code}"
    elif isinstance(payload, dict) and isinstance(payload.get("list"), list):
        captured.append(payload)
    else:
        list_error = "作品列表响应缺少 data.list"

async def capture_account(resp):
    try:
        data = await resp.json()
    except Exception:
        return
    payload = data.get("data") if isinstance(data, dict) else None
    user = payload.get("finderUser") if isinstance(payload, dict) else None
    if not isinstance(user, dict):
        return
    account_name = user.get("nickname") or ""
    account_id = user.get("finderUsername") or ""
    if not account_id and not account_name:
        return
    account.update({
        "account_id": account_id,
        "account_name": account_name,
        "avatar_url": user.get("headUrl") or user.get("avatarUrl") or "",
        "bio": user.get("signature") or "",
    })

def on_response(resp):
    nonlocal list_error
    url = urlsplit(resp.url)
    if url.hostname != "channels.weixin.qq.com":
        return
    if url.path.endswith("/cgi-bin/mmfinderassistant-bin/post/post_list"):
        if resp.ok:
            asyncio.get_running_loop().create_task(capture_posts(resp))
        else:
            list_error = f"作品列表接口返回 HTTP {resp.status}"
    elif resp.ok and url.path.endswith("/cgi-bin/mmfinderassistant-bin/auth/auth_data"):
        asyncio.get_running_loop().create_task(capture_account(resp))

page.on("response", on_response)
await page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60000)
for _ in range(60):
    await COLLECT.check(page)
    path = urlsplit(page.url).path.rstrip("/")
    if path in ("/login", "/login.html", "/platform/login", "/platform/login-for-iframe"):
        raise RuntimeError("视频号跳转到了登录页，请在账号绑定中重新扫码")
    if captured or list_error:
        break
    await page.wait_for_timeout(500)
print("[works] 初始响应", len(captured), "账号资料", bool(account))
if not captured:
    raise RuntimeError(list_error or "等待视频号作品列表接口响应超时")

items_by_id = {}

def normalize(raw):
    work_id = str(raw.get("objectId") or raw.get("id") or "")
    if not work_id:
        return None
    desc = raw.get("desc") if isinstance(raw.get("desc"), dict) else {}
    media = desc.get("media") or []
    media_type = desc.get("mediaType")
    ts = raw.get("createTime") or raw.get("postTime") or raw.get("create_time")
    if isinstance(ts, str) and ts.isdigit():
        ts = int(ts)
    if isinstance(ts, (int, float)) and ts > 1e12:
        ts = ts / 1000
    create_time = (
        datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(ts, (int, float)) and ts > 0
        else ""
    )
    if len(media) > 1 or media_type in (3, "3"):
        guessed_type = "图文"
    else:
        guessed_type = "视频"
    description = desc.get("description") or raw.get("description") or ""
    title = desc.get("title") or raw.get("title") or ""
    if not title and description:
        title = description[:60]
    return work_id, {
        "work_id": work_id,
        "cover_url": work_cover_url(raw),
        "title": title,
        "description": description,
        "media_type": guessed_type,
        "image_count": max(0, len(media) - 1),
        "create_time": create_time,
        "url": raw.get("url") or raw.get("shareUrl") or "",
        "play_count": raw.get("playCount") or raw.get("readCount") or raw.get("read_count") or 0,
        "digg_count": raw.get("likeCount") or raw.get("like_count") or 0,
        "comment_count": raw.get("commentCount") or raw.get("comment_count") or 0,
        "share_count": raw.get("forwardCount") or raw.get("shareCount") or raw.get("forward_count") or 0,
        "collect_count": raw.get("favCount") or raw.get("collectCount") or raw.get("fav_count") or 0,
    }

def collect(payloads):
    for payload in payloads:
        for raw in payload.get("list") or []:
            if not isinstance(raw, dict):
                continue
            parsed = normalize(raw)
            if parsed is None:
                continue
            items_by_id[parsed[0]] = parsed[1]

def check_pages(groups):
    for payload in groups:
        records = []
        for raw in payload.get("list") or []:
            key = str(raw.get("objectId") or raw.get("id") or "")
            records.append((key, items_by_id.get(key, {}).get("create_time", "")))
        if scan.page(records):
            return True
    return False

collect(captured)
stopped = check_pages(captured)
total_claimed = captured[0].get("totalCount") if captured else None
loaded = len(captured)
while loaded < max_pages and not stopped and captured[-1].get("continueFlag", True):
    if isinstance(total_claimed, int) and len(items_by_id) >= total_claimed:
        break
    next_page = (
        page.get_by_role("link", name="下一页", exact=True)
        .or_(page.get_by_text("下一页", exact=True))
        .or_(page.get_by_title("下一页", exact=True))
        .filter(visible=True)
        .first
    )
    await next_page.wait_for(state="visible", timeout=8000)
    before = len(captured)
    await COLLECT.before_action(page)
    await next_page.click(timeout=5000)
    for _ in range(24):
        await COLLECT.check(page)
        if len(captured) > before:
            break
        if list_error:
            raise RuntimeError(list_error)
        await page.wait_for_timeout(500)
    if len(captured) == before:
        raise RuntimeError("等待视频号下一页作品列表响应超时")
    collect(captured[before:])
    stopped = check_pages(captured[before:])
    loaded = len(captured)
    print(f"[works] 第 {loaded} 页，累计 {len(items_by_id)} 条")

items = sorted(items_by_id.values(), key=lambda x: x.get("create_time") or "", reverse=True)
OUTPUTS["_media_scan"] = scan.result(
    captured[-1].get("continueFlag") is False
    or isinstance(total_claimed, int) and len(items) >= total_claimed
)
OUTPUTS["items"] = items
OUTPUTS["total"] = len(items)
if total_claimed is not None:
    OUTPUTS["account_total"] = total_claimed
if account:
    OUTPUTS["account"] = {
        key: account.get(key)
        for key in ("account_id", "account_name", "avatar_url", "bio", "follower_count", "following_count")
        if account.get(key) not in (None, "")
    }
    if account.get("account_name"):
        OUTPUTS["account_name"] = account.get("account_name")
print(f"[works] 完成：共采集 {len(items)} 条作品")
'''

_TEMPLATE_DOUYIN_PUBLIC = '''from app.engine.douyin_public import collect_public_douyin
from app.engine.media_scan import MediaScan

scan = MediaScan(globals().get("MEDIA_SCAN", {}), int(INPUTS.get("max_pages") or 10))
OUTPUTS.update(await collect_public_douyin(page, COLLECT, START_URL, scan))
'''


_WORK_OUTPUTS = [
    {"name": "items", "description": "作品列表：work_id、title、description、media_type、duration_seconds、image_count、create_time、url、cover_url、play_count、digg_count、comment_count、share_count、collect_count"},
    {"name": "total", "description": "本次采集到的作品数量"},
    {"name": "account_total", "description": "账号下作品总数（可选）"},
    {"name": "account_name", "description": "账号昵称（可选）"},
]
_WORK_INPUTS = [
    {"name": "max_pages", "type": "number", "description": "最多翻页次数，默认 10", "default": 10, "required": False},
]

SCRIPT_TEMPLATES: dict[str, dict] = {
    "douyin_creator_works": {
        "name": "抖音创作者平台 · 作品数据采集",
        "platform": "douyin_creator",
        "platform_name": "抖音创作者平台",
        "description": "拦截抖音创作者中心作品列表接口，滚动翻页采集作品播放、点赞、评论、分享等数据。",
        "start_url": "https://creator.douyin.com/creator-micro/content/manage",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_DOUYIN,
        "suggested_interval_minutes": 360,
        "recommended_bindings": ["douyin_creator"],
    },
    "douyin_works": {
        "name": "抖音（主站） · 账号作品数据采集",
        "platform": "douyin",
        "platform_name": "抖音（主站）",
        "description": "打开抖音个人主页，监听作品列表接口滚动翻页，采集本人作品的播放、点赞、评论、分享、收藏等数据，并读取账号资料与粉丝数。",
        "start_url": "https://www.douyin.com/user/self",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_DOUYIN_MAIN,
        "suggested_interval_minutes": 360,
        "recommended_bindings": ["douyin"],
    },
    "bilibili_creator_works": {
        "name": "哔哩哔哩创作中心 · 投稿数据采集",
        "platform": "bilibili_creator",
        "platform_name": "哔哩哔哩创作中心",
        "description": "调用 B 站创作中心视频稿件与图文接口分页采集投稿数据，并读取账号资料、粉丝数与作品总数。",
        "start_url": "https://member.bilibili.com/platform/upload-manager/article",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_BILIBILI,
        "suggested_interval_minutes": 360,
        "recommended_bindings": ["bilibili_creator"],
    },
    "xiaohongshu_creator_notes": {
        "name": "小红书创作者平台 · 笔记数据采集",
        "platform": "xiaohongshu_creator",
        "platform_name": "小红书创作者平台",
        "description": "打开小红书笔记管理页，监听笔记列表接口滚动翻页，采集笔记浏览、点赞、评论、收藏等数据，并读取账号昵称、小红书号与粉丝数。",
        "start_url": "https://creator.xiaohongshu.com/new/note-manager",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_XHS,
        "suggested_interval_minutes": 360,
        "recommended_bindings": ["xiaohongshu_creator"],
    },
    "weixin_channels_works": {
        "name": "微信视频号助手 · 作品数据采集",
        "platform": "weixin_channels",
        "platform_name": "微信视频号助手",
        "description": "打开视频号助手内容管理页，监听作品列表接口滚动翻页，采集视频号作品的播放、点赞、评论、转发、收藏等数据；登录态失效时会提示重新扫码。",
        "start_url": "https://channels.weixin.qq.com/platform/post/list",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_WEIXIN,
        "suggested_interval_minutes": 360,
        "recommended_bindings": ["weixin_channels"],
    },
    "generic_works": {
        "name": "通用 · 作品数据采集模板",
        "platform": "",
        "platform_name": "通用模板",
        "description": "复制后按目标平台抓包结果修改接口 URL 关键字与字段映射即可使用。",
        "start_url": "",
        "inputs": _WORK_INPUTS,
        "outputs": _WORK_OUTPUTS,
        "code": _TEMPLATE_GENERIC,
        "suggested_interval_minutes": 1440,
        "recommended_bindings": [],
    },
}

def template_key_for_platform(platform: str) -> str | None:
    for key, template in SCRIPT_TEMPLATES.items():
        if template.get("platform") and template["platform"] == platform:
            return key
    return None


async def _consolidate_media_workspaces(db: AsyncSession) -> tuple[Workspace, bool]:
    existing_id = await db.scalar(select(Workspace.id).where(Workspace.name == MEDIA_WORKSPACE))
    # 在获取写锁前结束读取事务，确保 MySQL 在锁内读取最新数据。
    await db.commit()
    workspace = await _lock_media_workspace(db)
    legacy_ids = select(Workspace.id).where(Workspace.name.in_(LEGACY_MEDIA_WORKSPACES))
    platform_codes = {template["platform"] for template in SCRIPT_TEMPLATES.values()} - {""}
    platform_scripts = select(MediaScheduleTask.script_id).where(
        MediaScheduleTask.platform.in_(platform_codes), MediaScheduleTask.workspace_id != workspace.id
    )
    platform_templates = or_(*(
        (Script.name == template["name"]) & (Script.start_url == template["start_url"])
        for template in SCRIPT_TEMPLATES.values() if template["platform"]
    ))
    for script in await db.scalars(select(Script).where(
        or_(Script.workspace_id.is_(None), Script.workspace_id != workspace.id),
        or_(Script.workspace_id.in_(legacy_ids), Script.id.in_(platform_scripts), platform_templates),
    )):
        script.workspace_id = workspace.id
        await db.execute(update(MediaScheduleTask).where(
            MediaScheduleTask.script_id == script.id,
            MediaScheduleTask.workspace_id != workspace.id,
        ).values(workspace_id=workspace.id))
    await db.execute(update(MediaScheduleTask).where(
        MediaScheduleTask.workspace_id.in_(legacy_ids)
    ).values(workspace_id=workspace.id))
    await db.execute(delete(Workspace).where(Workspace.name.in_(LEGACY_MEDIA_WORKSPACES)))
    return workspace, existing_id is None


async def migrate_media_collection(db: AsyncSession) -> None:
    """合并历史平台空间与已能确定身份的重复账号。"""
    await _consolidate_media_workspaces(db)
    accounts = list(await db.scalars(
        select(MediaAccount).where(MediaAccount.account_id.is_not(None)).order_by(MediaAccount.id)
    ))
    canonical = {}
    for account in accounts:
        if not account.account_id:
            continue
        key = (_media_platforms(account.platform)[0], account.account_id)
        if key in canonical:
            await _merge_media_accounts(db, canonical[key], account)
        else:
            canonical[key] = account
    other_work = aliased(MediaWork)
    pairs = (await db.execute(select(
        MediaWork.media_account_id, other_work.media_account_id
    ).join(other_work, (MediaWork.work_id == other_work.work_id) & (
        MediaWork.media_account_id < other_work.media_account_id
    )).where(
        MediaWork.platform.in_(_media_platforms("douyin")),
        other_work.platform.in_(_media_platforms("douyin")),
    ).distinct().order_by(MediaWork.media_account_id, other_work.media_account_id))).all()
    merged = {}
    for first_id, second_id in pairs:
        first = await db.get(MediaAccount, merged.get(first_id, first_id))
        second = await db.get(MediaAccount, merged.get(second_id, second_id))
        if first is None or second is None or first.id == second.id:
            continue
        if first.account_id and second.account_id and first.account_id != second.account_id:
            continue
        first.account_id = first.account_id or second.account_id
        merged = {key: first.id if value == second.id else value for key, value in merged.items()}
        merged[second.id] = first.id
        await _merge_media_accounts(db, first, second)
    await db.commit()


async def add_public_douyin_account(
    db: AsyncSession, profile_url: str, *, viewer_binding_id: int | None = None,
    auto_select_viewer: bool = True,
) -> dict:
    try:
        url = normalize_douyin_profile_url(profile_url)
    except ValueError as exc:
        raise MediaError(str(exc)) from exc
    workspace = await _lock_media_workspace(db)
    viewers = select(AccountBinding.id).where(
        AccountBinding.platform == "douyin", AccountBinding.enabled.is_(True),
        AccountBinding.last_probe_status != "invalid", AccountBinding.cookie_count > 0,
    )
    if viewer_binding_id is not None and await db.scalar(viewers.where(AccountBinding.id == viewer_binding_id)) is None:
        raise MediaError("请选择有效的抖音主站登录账号作为访客")
    if auto_select_viewer and viewer_binding_id is None:
        eligible = list(await db.scalars(viewers.limit(2)))
        if len(eligible) == 1:
            viewer_binding_id = eligible[0]
    account = await _public_douyin_account(db, url)
    if account is None:
        account = MediaAccount(
            platform="douyin", platform_name=_platform_label("douyin"),
            account_name="抖音公开账号", extra={"public_profile_url": url},
        )
        db.add(account)
        await db.flush()
    candidates = await db.scalars(select(Script).where(
        Script.workspace_id == workspace.id, Script.start_url == url,
    ).order_by(Script.id))
    script = next((row for row in candidates if _public_douyin_target(
        row.code, row.start_url, row.inherit_global
    )), None)
    if script is None:
        script = Script(
            workspace_id=workspace.id, name=f"抖音公开主页 · {url[-8:]}",
            start_url=url, inputs=_WORK_INPUTS, outputs=_WORK_OUTPUTS,
            code=_TEMPLATE_DOUYIN_PUBLIC, inherit_global=False, binding_ids=[],
            run_mode="manual",
        )
        db.add(script)
        await db.flush()
    task = await db.scalar(select(MediaScheduleTask).where(
        MediaScheduleTask.script_id == script.id,
    ).order_by(MediaScheduleTask.id).limit(1))
    if task is None:
        task = MediaScheduleTask(
            workspace_id=workspace.id, name=script.name, script_id=script.id,
            media_account_id=account.id, binding_id=viewer_binding_id, platform="douyin", enabled=True,
            interval_minutes=360,
        )
        task.next_run_at = _compute_next_run(task)
        db.add(task)
    elif not auto_select_viewer or task.binding_id is None and viewer_binding_id is not None:
        task.binding_id = viewer_binding_id
    await db.commit()
    if task.last_execution_id is not None:
        execution = await db.get(Execution, task.last_execution_id)
        if execution is not None and execution.status in ("pending", "running"):
            return {"account_id": account.id, "schedule_id": task.id, "execution_id": execution.id}
    run = await trigger_schedule(db, task, trigger="manual")
    return {
        "account_id": account.id, "schedule_id": task.id,
        "execution_id": run.execution_id, "error": run.error,
    }


async def provision_platform_collection(db: AsyncSession) -> list[dict]:
    """为每个启用的平台账号绑定新建（或复用）采集脚本与定时任务。"""
    workspace, workspace_created = await _consolidate_media_workspaces(db)
    bindings = list(
        (
            await db.execute(
                select(AccountBinding)
                .where(AccountBinding.enabled.is_(True))
                .order_by(AccountBinding.id)
            )
        ).scalars()
    )
    results: list[dict] = []
    for binding in bindings:
        key = template_key_for_platform(binding.platform)
        if key is None:
            continue
        template = SCRIPT_TEMPLATES[key]
        scripts = list(
            (
                await db.execute(
                    select(Script)
                    .where(Script.workspace_id == workspace.id)
                    .order_by(Script.id)
                )
            ).scalars()
        )
        script = next(
            (row for row in scripts if list(row.binding_ids or []) == [binding.id]),
            None,
        )
        script_created = False
        if script is None:
            script = Script(
                workspace_id=workspace.id,
                name=template["name"],
                description=template["description"],
                start_url=template["start_url"],
                inputs=[dict(i) for i in template["inputs"]],
                outputs=[dict(o) for o in template["outputs"]],
                code=template["code"],
                inherit_global=True,
                binding_ids=[binding.id],
                run_mode="manual",
            )
            db.add(script)
            await db.flush()
            script_created = True

        task = (
            await db.execute(
                select(MediaScheduleTask)
                .where(
                    MediaScheduleTask.script_id == script.id,
                    MediaScheduleTask.binding_id == binding.id,
                )
                .order_by(MediaScheduleTask.id)
            )
        ).scalars().first()
        schedule_created = False
        if task is None:
            media_account = await _resolve_media_account(
                db, binding.platform, binding.platform_name, binding.account_id,
                binding.account_name or "", binding,
            )
            task = MediaScheduleTask(
                workspace_id=workspace.id,
                name=f"{template['platform_name']} · 定时作品采集",
                description=template["description"],
                script_id=script.id,
                binding_id=binding.id,
                media_account_id=media_account.id,
                platform=binding.platform,
                inputs={},
                schedule_type="interval",
                interval_minutes=int(template["suggested_interval_minutes"]),
                cron_expr="",
                # 登录态已失效的平台先不自动触发，重新扫码绑定后再启用
                enabled=binding.last_probe_status != "invalid",
                last_status="",
            )
            task.next_run_at = _compute_next_run(task)
            db.add(task)
            await db.flush()
            schedule_created = True

        results.append(
            {
                "platform": binding.platform,
                "platform_name": binding.platform_name,
                "binding_id": binding.id,
                "account_name": binding.account_name,
                "workspace_id": workspace.id,
                "workspace_name": workspace.name,
                "workspace_created": workspace_created and not results,
                "script_id": script.id,
                "script_created": script_created,
                "schedule_id": task.id,
                "schedule_created": schedule_created,
                "schedule_enabled": task.enabled,
                "skipped_reason": (
                    "登录态已失效，重新扫码绑定后再启用定时任务"
                    if binding.last_probe_status == "invalid"
                    else ""
                ),
            }
        )
    await db.commit()
    return results


def script_templates() -> list[dict]:
    return [
        {"key": key, **template, "recommended_bindings": list(template.get("recommended_bindings", []))}
        for key, template in SCRIPT_TEMPLATES.items()
    ]


async def create_script_from_template(
    db: AsyncSession, key: str, workspace_id: int | None, binding_id: int | None = None
) -> Script:
    template = SCRIPT_TEMPLATES.get(key)
    if template is None:
        raise MediaError("采集脚本模板不存在", 404)
    if template["platform"]:
        workspace_id = (await _lock_media_workspace(db)).id
    elif workspace_id is None or await db.get(Workspace, workspace_id) is None:
        raise MediaError("所属项目空间不存在")
    if binding_id is not None:
        binding = await db.get(AccountBinding, binding_id)
        if binding is None:
            raise MediaError("所选账号绑定不存在")
        if binding.platform != template["platform"]:
            raise MediaError("所选账号绑定平台与模板不匹配")
    script = Script(
        workspace_id=workspace_id,
        name=template["name"],
        description=template["description"],
        start_url=template["start_url"],
        inputs=[dict(i) for i in template["inputs"]],
        outputs=[dict(o) for o in template["outputs"]],
        code=template["code"],
        inherit_global=True,
        binding_ids=[binding_id] if binding_id else [],
        run_mode="manual",
    )
    db.add(script)
    await db.commit()
    await db.refresh(script)
    return script
