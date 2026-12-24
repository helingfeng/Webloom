-- 采织 Webloom 平台 MySQL 建表 DDL（由 scripts/gen_mysql_ddl.py 从 SQLAlchemy 模型生成，勿手工改列）
-- 改动模型后需重新执行：cd backend && python scripts/gen_mysql_ddl.py
-- 使用前先建库（表已显式声明 utf8mb4）：
-- CREATE DATABASE fishcode DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;


CREATE TABLE `account_bindings`
(
    `id`                  bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `platform`            varchar(64)          NOT NULL COMMENT '平台标识（内置媒体类型 key）',
    `platform_name`       varchar(255)         NOT NULL DEFAULT '' COMMENT '平台显示名称',
    `account_id`          varchar(128)         NULL COMMENT '平台账号 ID，未识别时为空',
    `account_name`        varchar(255)         NOT NULL DEFAULT '' COMMENT '账号昵称或自定义名称',
    `domain`              varchar(255)         NOT NULL DEFAULT '' COMMENT '绑定域名（覆盖该域及其子域）',
    `storage_state`       json                 NOT NULL COMMENT '登录态快照 JSON（cookies/origins，不回传）',
    `cookie_count`        int                  NOT NULL DEFAULT 0 COMMENT '已保存的 Cookie 数量',
    `storage_count`       int                  NOT NULL DEFAULT 0 COMMENT '已保存的 localStorage 条目数量',
    `enabled`             tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用：1-启用/0-停用',
    `probe_enabled`       tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否开启登录态探针保活：1-开启/0-关闭',
    `last_probe_at`       datetime             NULL COMMENT '最近一次探针时间',
    `last_probe_status`   varchar(16)          NOT NULL DEFAULT '' COMMENT '最近探针结果：空-未探测/ok/invalid/error',
    `last_probe_error`    text                 NOT NULL COMMENT '最近探针失败原因',
    `session_started_at`  datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '本次登录态绑定的开始时间',
    `created_at`          datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`          datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_account_bindings_platform_account` (`platform`, `account_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体平台账号绑定登录态表';

CREATE TABLE `account_probe_settings`
(
    `id`                bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '固定主键 1',
    `enabled`           tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用自动探针保活',
    `interval_seconds`  int                  NOT NULL DEFAULT 300 COMMENT '探针间隔秒数（默认 300 秒 = 5 分钟）',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='账号探针保活设置（固定单行）';

CREATE TABLE `browser_proxies`
(
    `id`                    bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`                  varchar(255)         NOT NULL COMMENT '代理名称',
    `proxy_enabled`         tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否使用网络代理：1-代理/0-直连',
    `window_mode`           varchar(16)          NOT NULL DEFAULT 'default' COMMENT '窗口模式：default-场景默认/headed-有窗口/headless-无头',
    `protocol`              varchar(16)          NOT NULL DEFAULT 'http' COMMENT '协议：http/https/socks5',
    `host`                  varchar(255)         NOT NULL COMMENT '代理主机',
    `port`                  int                  NOT NULL DEFAULT 8080 COMMENT '代理端口',
    `username`              varchar(255)         NOT NULL DEFAULT '' COMMENT '认证用户名（可为空）',
    `password`              text                 NOT NULL COMMENT '认证密码（可为空，不回传）',
    `user_agent`            varchar(1024)        NOT NULL DEFAULT '' COMMENT 'User-Agent；空值自动使用去 Headless 的 Chrome UA',
    `accept_language`       varchar(255)         NOT NULL DEFAULT 'zh-CN,zh;q=0.9' COMMENT 'Accept-Language 请求头',
    `locale`                varchar(32)          NOT NULL DEFAULT 'zh-CN' COMMENT '浏览器语言，如 zh-CN',
    `timezone`              varchar(64)          NOT NULL DEFAULT 'Asia/Shanghai' COMMENT 'IANA 时区，如 Asia/Shanghai',
    `viewport_width`        int                  NOT NULL DEFAULT 1440 COMMENT '页面视口宽度',
    `viewport_height`       int                  NOT NULL DEFAULT 900 COMMENT '页面视口高度',
    `screen_width`          int                  NOT NULL DEFAULT 1440 COMMENT '屏幕宽度',
    `screen_height`         int                  NOT NULL DEFAULT 900 COMMENT '屏幕高度',
    `device_scale_factor`   double               NOT NULL DEFAULT 1 COMMENT '设备像素比 DPR',
    `is_mobile`             tinyint(1) unsigned  NOT NULL DEFAULT '0' COMMENT '是否模拟移动端',
    `has_touch`             tinyint(1) unsigned  NOT NULL DEFAULT '0' COMMENT '是否启用触摸能力',
    `navigator_platform`    varchar(64)          NOT NULL DEFAULT '' COMMENT 'navigator.platform 值',
    `hardware_concurrency`  int                  NOT NULL DEFAULT 8 COMMENT 'navigator.hardwareConcurrency',
    `device_memory`         double               NOT NULL DEFAULT 8 COMMENT 'navigator.deviceMemory（GB）',
    `color_scheme`          varchar(16)          NOT NULL DEFAULT 'light' COMMENT '配色偏好 light/dark/no-preference',
    `extra_http_headers`    json                 NOT NULL COMMENT '附加 HTTP 请求头（JSON）',
    `enabled`               tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用：1-启用/0-停用',
    `remark`                text                 NOT NULL COMMENT '备注',
    `created_at`            datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`            datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='浏览器代理配置表';

CREATE TABLE `browser_proxy_settings`
(
    `id`        bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '固定主键 1',
    `enabled`   tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用浏览器代理：1-启用/0-直连',
    `strategy`  varchar(16)          NOT NULL DEFAULT 'round_robin' COMMENT '选择策略：random-随机/round_robin-轮询',
    `cursor`    int                  NOT NULL DEFAULT 0 COMMENT '轮询游标（上次使用的代理序号）',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='浏览器代理使用策略设置（固定单行）';

CREATE TABLE `data_views`
(
    `id`             bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`           varchar(255)         NOT NULL COMMENT '视图名称',
    `slug`           varchar(64)          NOT NULL COMMENT '对外取数标识（GET /api/data/{slug}）',
    `datasource_id`  bigint unsigned      NOT NULL COMMENT '逻辑关联数据源 ID（无外键）',
    `database`       varchar(255)         NOT NULL DEFAULT '' COMMENT '执行库（空为数据源默认库）',
    `sql`            text                 NOT NULL COMMENT '只读 SQL',
    `description`    text                 NOT NULL COMMENT '描述',
    `enabled`        tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用：1-启用/0-停用',
    `created_at`     datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`     datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `ix_data_views_datasource_id` (`datasource_id`) USING BTREE,
    UNIQUE KEY `ix_data_views_slug` (`slug`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='数据视图表（数据源 + 只读 SQL 对外取数）';

CREATE TABLE `datasources`
(
    `id`           bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`         varchar(255)     NOT NULL COMMENT '数据源名称',
    `host`         varchar(255)     NOT NULL COMMENT '主机',
    `port`         int              NOT NULL DEFAULT 3306 COMMENT '端口',
    `user`         varchar(255)     NOT NULL COMMENT '用户名',
    `password`     varchar(255)     NOT NULL DEFAULT '' COMMENT '密码（明文存储，接口不回传）',
    `database`     varchar(255)     NOT NULL DEFAULT '' COMMENT '默认库',
    `description`  text             NOT NULL COMMENT '描述',
    `created_at`   datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`   datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='外部数据源表';

CREATE TABLE `executions`
(
    `id`               bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `target_type`      varchar(20)      NOT NULL COMMENT '目标类型：script（兼容历史执行类型）',
    `target_id`        bigint unsigned  NOT NULL COMMENT '目标 ID',
    `mode`             varchar(20)      NOT NULL COMMENT '执行模式：manual-真实入参/mock-按输入定义生成 mock',
    `inputs`           json             NOT NULL COMMENT '输入参数 JSON',
    `status`           varchar(20)      NOT NULL DEFAULT 'pending' COMMENT '状态：pending/running/success/failed/timeout',
    `logs`             text             NOT NULL COMMENT '完整日志',
    `outputs`          json             NOT NULL COMMENT '输出结果 JSON',
    `script_snapshot`  json             NULL COMMENT '提交时的脚本与运行配置快照，兼容历史执行为空',
    `started_at`       datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开始时间',
    `finished_at`      datetime         NULL COMMENT '结束时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='脚本执行记录表';

CREATE TABLE `global_variables`
(
    `id`           bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`         varchar(255)         NOT NULL COMMENT '变量名',
    `value`        text                 NOT NULL COMMENT '配置内容（列表接口不回传）',
    `type`         varchar(50)          NOT NULL DEFAULT 'variable' COMMENT '类型：header/variable/localStorage/cookie',
    `domain`       varchar(255)         NOT NULL DEFAULT '' COMMENT '绑定域名（空为对全部域名生效）',
    `enabled`      tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用：1-启用/0-禁用',
    `description`  text                 NOT NULL COMMENT '备注',
    `created_at`   datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`   datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='全局变量表';

CREATE TABLE `media_accounts`
(
    `id`                    bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `binding_id`            bigint unsigned  NULL COMMENT '关联账号绑定 ID',
    `platform`              varchar(64)      NOT NULL COMMENT '平台标识',
    `platform_name`         varchar(255)     NOT NULL DEFAULT '' COMMENT '平台显示名称',
    `account_id`            varchar(128)     NULL COMMENT '平台账号 ID',
    `account_name`          varchar(255)     NOT NULL DEFAULT '' COMMENT '账号昵称',
    `avatar_url`            varchar(1024)    NOT NULL DEFAULT '' COMMENT '头像地址',
    `bio`                   text             NOT NULL COMMENT '账号简介',
    `follower_count`        bigint           NULL COMMENT '粉丝数（手动维护或采集）',
    `following_count`       bigint           NULL COMMENT '关注数（手动维护或采集）',
    `works_count`           bigint unsigned  NOT NULL DEFAULT 0 COMMENT '已入库作品数',
    `claimed_works_count`   bigint           NULL COMMENT '平台标记的账号作品总数',
    `total_play_count`      bigint unsigned  NOT NULL DEFAULT 0 COMMENT '作品累计播放数',
    `total_digg_count`      bigint unsigned  NOT NULL DEFAULT 0 COMMENT '作品累计点赞数',
    `total_comment_count`   bigint unsigned  NOT NULL DEFAULT 0 COMMENT '作品累计评论数',
    `total_share_count`     bigint unsigned  NOT NULL DEFAULT 0 COMMENT '作品累计分享数',
    `total_collect_count`   bigint unsigned  NOT NULL DEFAULT 0 COMMENT '作品累计收藏数',
    `latest_collection_at`  datetime         NULL COMMENT '最近一次作品采集时间',
    `extra`                 json             NOT NULL COMMENT '扩展信息 JSON',
    `created_at`            datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`            datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_media_accounts_binding` (`binding_id`) USING BTREE,
    KEY `ix_media_accounts_binding_id` (`binding_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体账号数据表';

CREATE TABLE `media_dashboards`
(
    `id`           bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`         varchar(255)         NOT NULL COMMENT '看板名称',
    `description`  text                 NOT NULL COMMENT '看板说明',
    `is_default`   tinyint(1) unsigned  NOT NULL DEFAULT '0' COMMENT '是否默认看板：1-是/0-否',
    `widgets`      json                 NOT NULL COMMENT '组件配置列表 [{id,type,title,span,config}]',
    `created_at`   datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`   datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体自定义数据看板表';

CREATE TABLE `media_schedule_tasks`
(
    `id`                       bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `workspace_id`             bigint unsigned      NOT NULL COMMENT '所属项目空间 ID',
    `name`                     varchar(255)         NOT NULL COMMENT '任务名称',
    `description`              text                 NOT NULL COMMENT '任务说明',
    `script_id`                bigint unsigned      NOT NULL COMMENT '采集脚本 ID',
    `binding_id`               bigint unsigned      NULL COMMENT '指定账号绑定 ID',
    `media_account_id`         bigint unsigned      NULL COMMENT '关联媒体账号数据 ID',
    `platform`                 varchar(64)          NOT NULL DEFAULT '' COMMENT '平台标识',
    `inputs`                   json                 NOT NULL COMMENT '运行输入参数 JSON',
    `deep_scan_enabled`        tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '启用历史深扫',
    `deep_scan_interval_days`  int                  NOT NULL DEFAULT 7 COMMENT '历史深扫间隔天数',
    `collection_state`         json                 NULL COMMENT '媒体采集进度',
    `schedule_type`            varchar(16)          NOT NULL DEFAULT 'interval' COMMENT '调度类型：interval-间隔/cron-表达式',
    `interval_minutes`         int                  NOT NULL DEFAULT 360 COMMENT '间隔分钟数（interval 类型）',
    `cron_expr`                varchar(128)         NOT NULL DEFAULT '' COMMENT 'cron 表达式（5 段，cron 类型）',
    `enabled`                  tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否启用：1-启用/0-停用',
    `last_run_at`              datetime             NULL COMMENT '最近一次触发时间',
    `next_run_at`              datetime             NULL COMMENT '下次计划运行时间',
    `last_execution_id`        bigint unsigned      NULL COMMENT '最近一次执行记录 ID',
    `last_status`              varchar(16)          NOT NULL DEFAULT '' COMMENT '最近一次运行状态',
    `last_error`               text                 NOT NULL COMMENT '最近一次运行失败原因',
    `created_at`               datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`               datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `ix_media_schedule_tasks_script_id` (`script_id`) USING BTREE,
    KEY `ix_media_schedule_tasks_workspace_id` (`workspace_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体定时采集任务表';

CREATE TABLE `media_task_runs`
(
    `id`            bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `task_id`       bigint unsigned  NOT NULL COMMENT '定时任务 ID',
    `execution_id`  bigint unsigned  NULL COMMENT '执行记录 ID',
    `trigger`       varchar(16)      NOT NULL DEFAULT 'schedule' COMMENT '触发方式：schedule-定时/manual-手动',
    `status`        varchar(16)      NOT NULL DEFAULT 'pending' COMMENT '触发时状态：pending/failed',
    `error`         text             NOT NULL COMMENT '提交失败原因',
    `started_at`    datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '触发时间',
    `finished_at`   datetime         NULL COMMENT '结束时间',
    `created_at`    datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `ix_media_task_runs_execution_id` (`execution_id`) USING BTREE,
    KEY `ix_media_task_runs_task_id` (`task_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体定时任务运行记录表';

CREATE TABLE `media_works`
(
    `id`                  bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `media_account_id`    bigint unsigned  NOT NULL COMMENT '媒体账号数据 ID',
    `binding_id`          bigint unsigned  NULL COMMENT '来源账号绑定 ID',
    `platform`            varchar(64)      NOT NULL DEFAULT '' COMMENT '平台标识',
    `platform_name`       varchar(255)     NOT NULL DEFAULT '' COMMENT '平台显示名称',
    `account_name`        varchar(255)     NOT NULL DEFAULT '' COMMENT '作者昵称',
    `work_id`             varchar(255)     NOT NULL COMMENT '作品 ID',
    `title`               text             NOT NULL COMMENT '作品标题',
    `description`         text             NOT NULL COMMENT '作品描述',
    `media_type`          varchar(32)      NOT NULL DEFAULT '' COMMENT '作品类型：视频/图文/其他',
    `duration_seconds`    double           NOT NULL DEFAULT 0 COMMENT '视频时长（秒）',
    `image_count`         int              NOT NULL DEFAULT 0 COMMENT '图片数量',
    `publish_at`          datetime         NULL COMMENT '发布时间',
    `url`                 text             NOT NULL COMMENT '作品链接',
    `cover_url`           varchar(2048)    NOT NULL DEFAULT '' COMMENT '作品封面链接',
    `play_count`          bigint unsigned  NOT NULL DEFAULT 0 COMMENT '播放数',
    `digg_count`          bigint unsigned  NOT NULL DEFAULT 0 COMMENT '点赞数',
    `comment_count`       bigint unsigned  NOT NULL DEFAULT 0 COMMENT '评论数',
    `share_count`         bigint unsigned  NOT NULL DEFAULT 0 COMMENT '分享数',
    `collect_count`       bigint unsigned  NOT NULL DEFAULT 0 COMMENT '收藏数',
    `raw`                 json             NOT NULL COMMENT '原始作品 JSON',
    `first_collected_at`  datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次采集时间',
    `last_collected_at`   datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '最近采集时间',
    `created_at`          datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`          datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_media_works_account_work` (`media_account_id`, `work_id`) USING BTREE,
    KEY `ix_media_works_media_account_id` (`media_account_id`) USING BTREE,
    KEY `ix_media_works_publish_at` (`publish_at`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='媒体作品数据表';

CREATE TABLE `query_history`
(
    `id`              bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `datasource_id`   bigint unsigned      NOT NULL COMMENT '逻辑关联数据源 ID（无外键）',
    `database`        varchar(255)         NOT NULL DEFAULT '' COMMENT '执行库',
    `sql`             text                 NOT NULL COMMENT '执行的 SQL',
    `success`         tinyint(1) unsigned  NOT NULL DEFAULT '0' COMMENT '是否成功：1-成功/0-失败',
    `statement_type`  varchar(20)          NOT NULL DEFAULT 'query' COMMENT '语句类型：query/execute',
    `columns`         json                 NOT NULL COMMENT '结果列名 JSON',
    `rows`            json                 NOT NULL COMMENT '结果行 JSON（最多 200 行样本）',
    `row_count`       int                  NOT NULL DEFAULT 0 COMMENT '真实行数',
    `truncated`       tinyint(1) unsigned  NOT NULL DEFAULT '0' COMMENT '结果是否被截断：1-是/0-否',
    `affected_rows`   int                  NOT NULL DEFAULT 0 COMMENT '影响行数',
    `elapsed_ms`      int                  NOT NULL DEFAULT 0 COMMENT '耗时（毫秒）',
    `error`           text                 NULL COMMENT '错误信息',
    `created_at`      datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    KEY `ix_query_history_datasource_id` (`datasource_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='SQL 执行历史表';

CREATE TABLE `scripts`
(
    `id`              bigint unsigned      NOT NULL AUTO_INCREMENT COMMENT '主键',
    `workspace_id`    bigint unsigned      NULL COMMENT '逻辑归属 Workspace（无外键）',
    `name`            varchar(255)         NOT NULL COMMENT '脚本名称',
    `description`     text                 NOT NULL COMMENT '描述',
    `start_url`       text                 NOT NULL COMMENT '起始 URL',
    `inputs`          json                 NOT NULL COMMENT '输入参数定义 [{name,type,description,default,required}]，type 含 string/number/boolean/secret/header/cookie/localStorage',
    `outputs`         json                 NOT NULL COMMENT '输出定义 [{name,description}]',
    `code`            text                 NOT NULL COMMENT '用户 Playwright 代码片段',
    `inherit_global`  tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '是否继承全局变量：1-继承/0-不继承',
    `binding_ids`     json                 NOT NULL COMMENT '使用账号绑定：每平台可指定一个绑定 ID（空为按域名匹配各平台最早启用绑定）',
    `run_mode`        varchar(16)          NOT NULL DEFAULT 'manual' COMMENT '运行方式：manual-手动',
    `headless`        tinyint(1) unsigned  NOT NULL DEFAULT '1' COMMENT '历史字段，窗口模式由客户端配置决定',
    `created_at`      datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`      datetime             NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `ix_scripts_workspace_id` (`workspace_id`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='网页采集脚本表';

CREATE TABLE `skills`
(
    `id`               bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`             varchar(255)     NOT NULL COMMENT '技能名称',
    `description`      text             NOT NULL COMMENT '描述',
    `prompt_template`  text             NOT NULL COMMENT '提示词模板',
    `example_code`     text             NOT NULL COMMENT '示例代码',
    `example_inputs`   json             NOT NULL COMMENT '示例输入 JSON',
    `example_outputs`  json             NOT NULL COMMENT '示例输出 JSON',
    `created_at`       datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`       datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='脚本技能模板表';

CREATE TABLE `workspaces`
(
    `id`           bigint unsigned  NOT NULL AUTO_INCREMENT COMMENT '主键',
    `name`         varchar(255)     NOT NULL COMMENT '空间名称',
    `description`  text             NOT NULL COMMENT '描述',
    `created_at`   datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `updated_at`   datetime         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY (`name`) USING BTREE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='项目空间表';
