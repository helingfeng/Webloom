from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.engine.runner import validate_script_code
from app.engine.parameters import normalize_definitions
from app.models.script import Script
from app.models.account_binding import AccountBinding
from app.schemas.script import ScriptCreate, ScriptUpdate
from app.services import workspace_service


async def get_scripts(
    db: AsyncSession, skip: int = 0, limit: int = 100, workspace_id: int | None = None
) -> list[Script]:
    stmt = select(Script)
    if workspace_id is not None:
        stmt = stmt.where(Script.workspace_id == workspace_id)
    result = await db.execute(
        stmt.order_by(Script.updated_at.desc(), Script.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()


async def get_script(db: AsyncSession, script_id: int) -> Script | None:
    result = await db.execute(select(Script).where(Script.id == script_id))
    return result.scalar_one_or_none()


async def _validate_workspace(db: AsyncSession, workspace_id: int) -> None:
    ws = await workspace_service.get_workspace(db, workspace_id)
    if not ws:
        raise ValueError(f"项目空间 {workspace_id} 不存在")


async def _validate_bindings(db: AsyncSession, binding_ids: list[int]) -> list[int]:
    clean: list[int] = []
    for item in binding_ids:
        try:
            bid = int(item)
        except (TypeError, ValueError):
            raise ValueError("账号绑定 ID 必须是整数") from None
        if bid not in clean:
            clean.append(bid)
    if clean:
        existing = dict((await db.execute(
            select(AccountBinding.id, AccountBinding.platform).where(AccountBinding.id.in_(clean))
        )).tuples().all())
        missing = [i for i in clean if i not in existing]
        if missing:
            raise ValueError(f"账号绑定不存在：{', '.join(str(i) for i in missing)}")
        if len(set(existing.values())) != len(clean):
            raise ValueError("同一平台只能选择一个绑定账号")
    return clean


async def create_script(db: AsyncSession, script_in: ScriptCreate) -> Script:
    if script_in.code.strip():
        validate_script_code(script_in.code)
    await _validate_workspace(db, script_in.workspace_id)
    payload = _validated_payload(script_in)
    payload["binding_ids"] = await _validate_bindings(db, payload.get("binding_ids") or [])
    script = Script(**payload)
    db.add(script)
    await db.commit()
    await db.refresh(script)
    return script


async def update_script(
    db: AsyncSession, script: Script, script_in: ScriptUpdate
) -> Script:
    if script_in.code.strip():
        validate_script_code(script_in.code)
    if script_in.workspace_id != script.workspace_id:
        await _validate_workspace(db, script_in.workspace_id)
    payload = _validated_payload(script_in)
    payload["binding_ids"] = await _validate_bindings(db, payload.get("binding_ids") or [])
    for key, value in payload.items():
        setattr(script, key, value)
    await db.commit()
    await db.refresh(script)
    return script


async def delete_script(db: AsyncSession, script: Script) -> None:
    await db.delete(script)
    await db.commit()


async def batch_delete(db: AsyncSession, ids: list[int]) -> int:
    result = await db.execute(select(Script.id).where(Script.id.in_(ids)))
    existing = set(result.scalars().all())
    missing = [i for i in ids if i not in existing]
    if missing:
        raise ValueError(f"脚本不存在：{', '.join(str(i) for i in missing)}")
    unique_ids = list(existing)
    await db.execute(delete(Script).where(Script.id.in_(unique_ids)))
    await db.commit()
    return len(unique_ids)


def _validated_payload(payload: ScriptCreate | ScriptUpdate) -> dict:
    data = payload.model_dump()
    data["name"] = data["name"].strip()
    data["start_url"] = data["start_url"].strip()
    if not data["name"] or len(data["name"]) > 255:
        raise ValueError("脚本名称不能为空且最长 255 字符")
    data["inputs"] = normalize_definitions(data["inputs"])
    names = set()
    for output in data["outputs"]:
        output["name"] = output["name"].strip()
        if not output["name"] or output["name"] in names:
            raise ValueError("输出字段名不能为空或重复")
        names.add(output["name"])
    return data
