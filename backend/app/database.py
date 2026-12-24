from pathlib import Path

from sqlalchemy import BigInteger, Integer, MetaData, event, inspect, select, text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from app.config import settings

# SQLite 必须使用 INTEGER PRIMARY KEY 才有自增行为，不能仅依赖整数亲和性。
BigIntUnsigned = (
    BigInteger()
    .with_variant(BIGINT(unsigned=True), "mysql")
    .with_variant(Integer(), "sqlite")
)

_engine_kwargs: dict = {
    "echo": False,
    "future": True,
    "pool_pre_ping": True,
    "pool_recycle": 3600,
}
# 连接池参数仅 MySQL 方言支持（SQLite 测试库不接受这些参数）
if settings.database_url.startswith("mysql"):
    _engine_kwargs["pool_size"] = settings.database_pool_size
    _engine_kwargs["max_overflow"] = settings.database_max_overflow
elif settings.database_url.startswith("sqlite"):
    database_path = make_url(settings.database_url).database
    if database_path and database_path != ":memory:":
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    _engine_kwargs["connect_args"] = {"timeout": 30}

engine = create_async_engine(settings.database_url, **_engine_kwargs)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

Base = declarative_base()


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


def _migrate_account_binding_accounts(conn: Connection) -> None:
    inspector = inspect(conn)
    columns = {column["name"] for column in inspector.get_columns("account_bindings")}
    if "account_id" not in columns:
        conn.execute(text("ALTER TABLE `account_bindings` ADD COLUMN `account_id` VARCHAR(128) NULL"))
    if "account_name" not in columns:
        conn.execute(text("ALTER TABLE `account_bindings` ADD COLUMN `account_name` VARCHAR(255) NOT NULL DEFAULT ''"))

    unique_keys = inspector.get_unique_constraints("account_bindings") + [
        index for index in inspector.get_indexes("account_bindings") if index["unique"]
    ]
    legacy_keys = [key for key in unique_keys if key["column_names"] == ["platform"]]
    if conn.dialect.name == "sqlite" and legacy_keys:
        # SQLite 表级 UNIQUE 约束无法单独删除。重建表并保留全部绑定 ID 和登录态。
        table = Base.metadata.tables["account_bindings"].to_metadata(
            MetaData(), name="account_bindings_new"
        )
        source_columns = {column["name"] for column in inspector.get_columns("account_bindings")}
        names = ", ".join(f"`{name}`" for name in table.columns.keys())
        # 兼容尚未添加新列的旧库：缺失列在重建时按默认值/原时间回填。
        values = ", ".join(
            "`created_at`" if name == "session_started_at" and name not in source_columns
            else "CURRENT_TIMESTAMP" if name == "session_started_at"
            else "COALESCE(`last_probe_status`, '')" if name == "last_probe_status"
            else "COALESCE(`last_probe_error`, '')" if name == "last_probe_error"
            else f"`{name}`"
            for name in table.columns.keys()
        )
        with conn.begin_nested():
            table.create(conn)
            conn.execute(text(f"INSERT INTO `account_bindings_new` ({names}) SELECT {values} FROM `account_bindings`"))
            conn.execute(text("DROP TABLE `account_bindings`"))
            conn.execute(text("ALTER TABLE `account_bindings_new` RENAME TO `account_bindings`"))
        return

    if not any(key["column_names"] == ["platform", "account_id"] for key in unique_keys):
        conn.execute(text(
            "CREATE UNIQUE INDEX `uq_account_bindings_platform_account` "
            "ON `account_bindings` (`platform`, `account_id`)"
        ))
    if conn.dialect.name == "mysql":
        for name in {key["name"] for key in legacy_keys}:
            index_name = conn.dialect.identifier_preparer.quote(name)
            conn.execute(text(f"ALTER TABLE `account_bindings` DROP INDEX {index_name}"))


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # 简单迁移：为已有表补充新增列（create_all 不会更新已有表；裸 SQL 用反引号兼容 MySQL，SQLite 也支持）
        def _migrate(sync_conn):
            inspector = inspect(sync_conn)
            if "browser_proxies" in inspector.get_table_names():
                columns = {
                    c["name"] for c in inspector.get_columns("browser_proxies")
                }
                proxy_columns = {
                    "proxy_enabled": "BOOLEAN NOT NULL DEFAULT 1",
                    "window_mode": "VARCHAR(16) NOT NULL DEFAULT 'default'",
                    "user_agent": "VARCHAR(1024) DEFAULT ''",
                    "accept_language": "VARCHAR(255) DEFAULT 'zh-CN,zh;q=0.9'",
                    "locale": "VARCHAR(32) DEFAULT 'zh-CN'",
                    "timezone": "VARCHAR(64) DEFAULT 'Asia/Shanghai'",
                    "viewport_width": "INTEGER DEFAULT 1440",
                    "viewport_height": "INTEGER DEFAULT 900",
                    "screen_width": "INTEGER DEFAULT 1440",
                    "screen_height": "INTEGER DEFAULT 900",
                    "device_scale_factor": "FLOAT DEFAULT 1",
                    "is_mobile": "BOOLEAN DEFAULT 0",
                    "has_touch": "BOOLEAN DEFAULT 0",
                    "navigator_platform": "VARCHAR(64) DEFAULT ''",
                    "hardware_concurrency": "INTEGER DEFAULT 8",
                    "device_memory": "INTEGER DEFAULT 8",
                    "color_scheme": "VARCHAR(16) DEFAULT 'light'",
                    "extra_http_headers": "JSON",
                }
                added_columns: set[str] = set()
                for name, ddl in proxy_columns.items():
                    if name not in columns:
                        sync_conn.execute(
                            text(
                                f"ALTER TABLE `browser_proxies` ADD COLUMN `{name}` {ddl}"
                            )
                        )
                        added_columns.add(name)
                if "locale" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `locale` = 'zh-CN' "
                            "WHERE `locale` IS NULL OR `locale` = ''"
                        )
                    )
                if "timezone" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `timezone` = 'Asia/Shanghai' "
                            "WHERE `timezone` IS NULL OR `timezone` = ''"
                        )
                    )
                if "accept_language" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `accept_language` = "
                            "'zh-CN,zh;q=0.9' WHERE `accept_language` IS NULL OR `accept_language` = ''"
                        )
                    )
                if "viewport_width" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `viewport_width` = 1440, "
                            "`viewport_height` = 900 WHERE `viewport_width` IS NULL OR `viewport_width` = 0"
                        )
                    )
                if "screen_width" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `screen_width` = 1440, "
                            "`screen_height` = 900 WHERE `screen_width` IS NULL OR `screen_width` = 0"
                        )
                    )
                if "device_scale_factor" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `device_scale_factor` = 1 "
                            "WHERE `device_scale_factor` IS NULL OR `device_scale_factor` = 0"
                        )
                    )
                if "hardware_concurrency" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `hardware_concurrency` = 8 "
                            "WHERE `hardware_concurrency` IS NULL OR `hardware_concurrency` = 0"
                        )
                    )
                if "device_memory" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `device_memory` = 8 "
                            "WHERE `device_memory` IS NULL OR `device_memory` = 0"
                        )
                    )
                if "extra_http_headers" in added_columns:
                    sync_conn.execute(
                        text(
                            "UPDATE `browser_proxies` SET `extra_http_headers` = '{}' "
                            "WHERE `extra_http_headers` IS NULL"
                        )
                    )
            if "scripts" in inspector.get_table_names():
                columns = {c["name"] for c in inspector.get_columns("scripts")}
                if "inherit_global" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `scripts` ADD COLUMN inherit_global BOOLEAN DEFAULT 1"
                        )
                    )
                if "run_mode" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `scripts` ADD COLUMN run_mode VARCHAR(16) DEFAULT 'manual'"
                        )
                    )
                if "headless" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `scripts` ADD COLUMN headless BOOLEAN DEFAULT 1"
                        )
                    )
                if "binding_ids" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `scripts` ADD COLUMN `binding_ids` JSON"
                        )
                    )
                sync_conn.execute(
                    text(
                        "UPDATE `scripts` SET `binding_ids` = '[]' WHERE `binding_ids` IS NULL"
                    )
                )
            if "executions" in inspector.get_table_names():
                columns = {c["name"] for c in inspector.get_columns("executions")}
                if "script_snapshot" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `executions` ADD COLUMN `script_snapshot` JSON"
                        )
                    )
            if "account_bindings" in inspector.get_table_names():
                columns = {c["name"] for c in inspector.get_columns("account_bindings")}
                if "probe_enabled" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `account_bindings` ADD COLUMN `probe_enabled` BOOLEAN NOT NULL DEFAULT 1"
                        )
                    )
                if "last_probe_at" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `account_bindings` ADD COLUMN `last_probe_at` DATETIME NULL"
                        )
                    )
                if "last_probe_status" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `account_bindings` ADD COLUMN `last_probe_status` VARCHAR(16) DEFAULT ''"
                        )
                    )
                if "last_probe_error" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `account_bindings` ADD COLUMN `last_probe_error` TEXT"
                        )
                    )
                if "session_started_at" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `account_bindings` ADD COLUMN `session_started_at` DATETIME NULL"
                        )
                    )
                    # 存量绑定没有独立登录会话时间，回填为原绑定创建时间。
                    sync_conn.execute(
                        text(
                            "UPDATE `account_bindings` SET `session_started_at` = `created_at` "
                            "WHERE `session_started_at` IS NULL"
                        )
                    )
                _migrate_account_binding_accounts(sync_conn)
            if "global_variables" in inspector.get_table_names():
                columns = {c["name"] for c in inspector.get_columns("global_variables")}
                if "domain" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `global_variables` ADD COLUMN domain VARCHAR(255) DEFAULT ''"
                        )
                    )
            if "media_works" in inspector.get_table_names():
                columns = {column["name"] for column in inspector.get_columns("media_works")}
                if "cover_url" not in columns:
                    comment = " COMMENT '作品封面链接'" if sync_conn.dialect.name == "mysql" else ""
                    sync_conn.execute(text(
                        "ALTER TABLE `media_works` ADD COLUMN `cover_url` VARCHAR(2048) NOT NULL DEFAULT ''"
                        + comment
                    ))
                    from app.engine.media_cover import work_cover_url

                    works = Base.metadata.tables["media_works"]
                    last_id = 0
                    while rows := sync_conn.execute(select(works.c.id, works.c.raw).where(
                        works.c.id > last_id
                    ).order_by(works.c.id).limit(500)).all():
                        for work_id, raw in rows:
                            if isinstance(raw, dict) and (cover := work_cover_url(raw)):
                                sync_conn.execute(works.update().where(works.c.id == work_id).values(
                                    cover_url=cover, updated_at=works.c.updated_at,
                                ))
                        last_id = rows[-1].id
            if "media_schedule_tasks" in inspector.get_table_names():
                columns = {column["name"] for column in inspector.get_columns("media_schedule_tasks")}
                schedule_columns = {
                    "collection_state": "JSON",
                    "deep_scan_enabled": "BOOLEAN NOT NULL DEFAULT 1",
                    "deep_scan_interval_days": "INTEGER NOT NULL DEFAULT 7",
                }
                for name, ddl in schedule_columns.items():
                    if name not in columns:
                        sync_conn.execute(text(
                            f"ALTER TABLE `media_schedule_tasks` ADD COLUMN `{name}` {ddl}"
                        ))
            # ---- workspace 归属迁移（幂等）----
            if "workspaces" in inspector.get_table_names():
                # 仅空表时插入默认空间（条件是表空而非名字不存在，避免删除后被复活）
                count = sync_conn.execute(
                    text("SELECT COUNT(*) FROM workspaces")
                ).scalar()
                if not count:
                    sync_conn.execute(
                        text(
                            "INSERT INTO `workspaces` (name, description, created_at, updated_at) "
                            "VALUES ('默认空间', '系统迁移自动创建', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                        )
                    )
                for table in ("scripts",):
                    if table in inspector.get_table_names():
                        columns = {c["name"] for c in inspector.get_columns(table)}
                        if "workspace_id" not in columns:
                            sync_conn.execute(
                                text(
                                    f"ALTER TABLE `{table}` ADD COLUMN workspace_id INTEGER"
                                )
                            )
                            # create_all 不会为 ALTER 补的列建索引，手动补
                            # （MySQL 无 CREATE INDEX IF NOT EXISTS，用 inspector 判断是否已存在）
                            index_names = {
                                ix["name"] for ix in inspector.get_indexes(table)
                            }
                            if f"ix_{table}_workspace_id" not in index_names:
                                sync_conn.execute(
                                    text(
                                        f"CREATE INDEX `ix_{table}_workspace_id` "
                                        f"ON `{table}` (workspace_id)"
                                    )
                                )
                        # 回填存量数据指向默认空间（优先"默认空间"，无则第一个空间）
                        sync_conn.execute(
                            text(
                                f"UPDATE `{table}` SET workspace_id = ("
                                "  SELECT id FROM `workspaces` WHERE name = '默认空间' "
                                "  UNION ALL SELECT id FROM `workspaces` LIMIT 1"
                                ") WHERE workspace_id IS NULL"
                            )
                        )
            # ---- data_views.database 迁移（幂等）----
            if "data_views" in inspector.get_table_names():
                columns = {c["name"] for c in inspector.get_columns("data_views")}
                if "database" not in columns:
                    sync_conn.execute(
                        text(
                            "ALTER TABLE `data_views` ADD COLUMN `database` VARCHAR(255) DEFAULT ''"
                        )
                    )

        await conn.run_sync(_migrate)
