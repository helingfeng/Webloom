<img src="frontend/public/brand-mark.svg" width="72" height="72" alt="采织 Webloom Logo" />

# 采织 Webloom

**让网页信息，织成可用数据。**

“采”是采集，“织”是将零散信息组织成可复用的数据。Webloom 取自 Web 与 Loom（织机），Logo 以三条交织的信息线汇成整齐的数据单元，表达从网页到结构化数据的过程。

以 MCP 为主入口的网页数据采集平台：AgentHarness 根据提示词探索网页、编写和验证 Playwright Python 脚本，保存后可定时执行并查看采集结果。脚本创作规范内置 MCP，无需额外 Skills。

## 开源说明与贡献

项目源码：[helingfeng/Webloom](https://github.com/helingfeng/Webloom)。欢迎交流使用经验、反馈问题，一起完善 Webloom。

- 问题反馈与功能建议：请提交 [Issue](https://github.com/helingfeng/Webloom/issues)，附上复现步骤、版本和已脱敏的错误信息。
- 代码与文档贡献：欢迎提交 [Pull Request](https://github.com/helingfeng/Webloom/pulls)，说明改动目的和验证结果；开发约定见 [AGENTS.md](AGENTS.md)。
- 提交内容请勿包含账号密码、Cookie、Token、授权密钥或真实业务数据；截图和示例使用演示数据。
- 开源许可证：本项目采用 [MIT License](LICENSE)，允许依许可证使用、修改和分发，包括商业用途；请保留版权及许可声明。第三方组件遵循各自的许可证和授权要求。

## 合法使用与责任声明

以下为负责任使用提醒，不构成 MIT 许可证的附加授权条件。

Webloom 是通用网页数据采集工具，仅用于合法、获得授权的数据采集、开发测试和研究。使用前请确认目标网站的访问规则、授权范围和数据使用条件，并遵守适用法律法规。源码公开不代表已获得任何目标网站或数据权利人的授权。

禁止使用本项目从事以下行为：

- 未经授权访问系统、绕过登录或访问控制，窃取或使用他人的账号、Cookie、Token 等凭证。
- 非法收集、买卖、泄露个人信息、商业秘密或其他受保护数据，侵犯隐私、知识产权及其他合法权益。
- 通过恶意高频请求、并发轰炸或其他方式干扰目标服务，或利用采集功能开展攻击、欺诈等违法活动。

请仅采集实现目的所必需的数据，妥善保护登录凭证和采集结果，合理设置访问频率、存储期限及对外接口权限。遇到验证码、访问拒绝、限流或明确禁止采集的提示时，应停止并核实授权，不得通过更换身份或凭证反复规避限制。

使用者应对自身的采集、调用、存储和分发行为负责。项目维护者不认可、不支持任何非法用途；本说明不构成对具体采集行为合法性的保证，也不替代适用法律或相关授权约定。

## 使用流程

1. AgentHarness 连接 `http://127.0.0.1:8000/mcp`，完成页面探索、脚本试跑和保存。
2. 在「脚本管理」运行已保存的脚本，也可从「定时采集」为媒体账号配置周期任务。
3. 在「执行记录」查看日志和结果，在「作品数据」查看入库的媒体作品。

| 页面 | 用途 |
|---|---|
| `/mcp` | MCP 接入与工具列表 |
| `/scripts` | 脚本管理与运行 |
| `/executions` | 执行记录、日志与结果 |
| `/media/schedules` | 媒体定时采集 |
| `/media/works` | 媒体作品、封面与统计 |

开发分层、执行引擎和数据源约定见 [AGENTS.md](AGENTS.md)。第一次使用可完成下方[图文上手示例](#上手示例采集图书目录)。

## 环境与安装

需要 Python 3.13、Node.js `^22.18.0` 或 `>=24.12.0`。默认使用 **SQLite + 本地执行器**，无需安装 MySQL、Redis，也无需启动独立 worker，适合快速部署与测试。MySQL 和 Redis 队列仍可按需启用。

```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/playwright install chromium
cp -n .env.example .env
```

新环境复制示例配置后即可启动。未设置 `DATABASE_URL` 时，自动在 `backend/storage/webloom.db` 创建数据库；不读取历史的 `backend/storage/app.db`。

已有 `.env` 中的 MySQL 地址会继续生效。要切换为轻量测试环境，请在 `backend/.env` 中明确设置（以下相对路径适用于从 backend 目录启动）：

```dotenv
DATABASE_URL=sqlite+aiosqlite:///./storage/webloom.db
EXECUTION_BACKEND=local
```

服务自动建表和执行幂等迁移。切换连接地址不会自动迁移或删除原数据库的数据；测试完成后可切回原连接。不要覆盖已有的本机凭证或提交真实 `.env`、数据库文件。

也可以临时覆盖环境变量，直接体验而不编辑原 `.env`：

```bash
cd backend
env EXECUTION_BACKEND=local DATABASE_URL=sqlite+aiosqlite:///./storage/webloom.db \
  ./venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

切换执行后端前先停止原来的 API/MCP 服务和独立 worker，避免不同执行器同时处理同一个数据库中的任务。

## 启动

### 完整平台

默认本地模式只需两个终端，无外部数据库或队列服务：

```bash
# 后端 API、MCP 与内置任务执行器（只运行一个服务进程）
cd backend
./venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
# 前端
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

打开 `http://127.0.0.1:5173`。前端代理 `/api`（含 WebSocket）、`/mcp`、`/storage` 到后端。检查 `GET http://127.0.0.1:8000/api/health`，队列应显示 `available=true`、`worker_alive=true`。

本地模式还会显示 `execution_backend=local`、默认 `database=sqlite`。任务先保存到数据库，再由进程内执行器按 `MAX_CONCURRENT_EXECUTIONS` 调度；服务重启会将中断的 running 任务标为失败，并继续执行已保存的 pending 任务。日志通过数据库增量推送，无需 Redis。SQLite 使用 WAL 和锁等待以支持并发读写。

本地执行器带进程锁：同一存储目录只允许一个完整应用或最小 MCP 进程，使用 `--workers 1`。修改执行代码后重启服务；正在运行的任务会中断，排队记录保留。备份 SQLite 时请先停止服务，再备份数据库文件及存储目录。

### 可选：MySQL / Redis 部署

数据库类型与执行后端独立选择：SQLite、MySQL 均可搭配 local 或 redis 模式。MySQL 需先建库，DSN 驱动使用 `mysql+aiomysql://`；建表参考见 `backend/mysql_ddl.sql`。

```dotenv
# backend/.env；填写自己的连接信息
DATABASE_URL=mysql+aiomysql://user:password@127.0.0.1:3306/webloom?charset=utf8mb4
EXECUTION_BACKEND=redis
REDIS_URL=redis://:password@127.0.0.1:6379/0
```

Redis 模式下，先启动数据库和 Redis，再启动 API、前端以及**唯一的独立 worker**：

```bash
cd backend
./venv/bin/python -m app.worker
```

API 和 worker 必须使用相同配置；worker 不带自动 reload，修改执行代码后需手动重启。Redis 模式不会在队列故障时自动切换为本地执行；提交失败返回 503。Redis URL 中的密码特殊字符需做 URL 编码。

### 仅 MCP 创作

只需要 MCP 时可使用最小入口，不启动前端和管理 REST。默认 SQLite/local 模式同样支持保存和持久执行脚本，无需 MySQL、Redis 或 worker：

```bash
cd backend
./venv/bin/python -m uvicorn app.mcp_main:app --host 127.0.0.1 --port 8000
```

此入口与完整后端二选一使用同一端口。AgentHarness 配置：

```json
{"mcpServers":{"webloom":{"url":"http://127.0.0.1:8000/mcp"}}}
```

创作链路为 `open_page` / `browse_page` → `preview_script` → `create_script` / `update_script` → `close_page`。探索会话最多 4 个，空闲 10 分钟回收；试跑使用独立浏览器，代码须包含完整导航与采集步骤。启动单个 MCP 进程，避免会话分散。

MCP 提供脚本创作、验证、执行和全局变量管理。`run_script` 和后台执行的持久任务使用选定的执行后端，只有 redis 模式需要 Redis 与独立 worker；使用 DATA_VIEWS 的脚本也通过持久任务验证。

MCP 可直接管理全局变量与用户提供的登录态，无需额外 Skills：

- `list_global_variables(domain, type, enabled, skip, limit)` 返回 `{items,total}` 元数据与 `has_value`，不含明文；domain 支持目标 URL，筛选包含通用/父域配置，limit 上限 100。
- `create_global_variable(name, value, type, domain, ...)` 保存单个 Cookie、Header、localStorage 项或普通变量；先列表查重，同类型/名称/域名项通过更新替换。
- `update_global_variable(var_id, ...)` 部分更新；未传 value 保留，空字符串清空，`enabled=false` 停用但保留值。
- `delete_global_variable(var_id)` 删除配置，重复删除安全。

Cookie 用 `type="cookie"`，Authorization 用 `type="header"`，浏览器存储用 `type="localStorage"`；`variable` 仅注入 `GLOBAL_VARS`，不会自动登录。登录态应绑定具体 domain，避免留空对所有站点生效；凭证只放 value，不写脚本、默认值、备注或输出。所有 MCP 列表/写入结果均不含 value，不提供明文读取工具。保存后新探索会话、试跑与继承全局变量的任务自动注入；已有探索会话需关闭重开。该工具集保存明确提供的值，不自动提取浏览器 Cookie，也不清除站点冷却。

## 上手示例：采集图书目录

先按上文启动完整平台。下面用 [Books to Scrape](https://books.toscrape.com/) 的图书列表演示；这是供网页采集练习的示例站点，价格和评分不代表真实商品信息。

以下图片是当前前端的真实界面截图，书名、价格、应用和任务均为隔离的演示数据，并非目标站点的实际采集结果。

### 1. 连接 MCP

打开「MCP 服务」，复制客户端配置到 AgentHarness，连接 `http://127.0.0.1:8000/mcp`。连接成功后，AI 即可调用页面探索、脚本试跑和保存工具，无需安装额外 Skills。页面也可查看浏览器引擎和采集节流策略。

![MCP 服务：查看接入配置、浏览器引擎和采集策略](docs/images/01-mcp-connection.png)

### 2. 用提示词创作并验证脚本

把下面这段提示词发送给已连接 MCP 的 AgentHarness：

```text
使用 Webloom MCP，为 https://books.toscrape.com/ 创建一个图书目录采集脚本。

先探索真实页面，再编写、试跑并保存到「演示空间」；空间不存在时创建。
只读取当前列表页，不逐条进入详情，最多 20 条。
提取 title（书名）、price（原始价格文本）、availability（库存状态）、url（详情链接）。
定义 url 字符串参数，默认上述地址；limit 数字参数，默认 20。
将列表写入 OUTPUTS["items"]，按详情链接去重，并声明 items 输出字段。
复用平台浏览器，遵守访问间隔和请求预算；遇到登录限制或验证页面时停止。
试跑通过后保存脚本，告诉我 script_id、输入参数和验证结果。
```

在「脚本管理」中打开保存的脚本，可以检查代码、输入参数和输出字段。在「调试运行」填写参数后点击「保存并运行」，查看执行状态与结果。需要登录的站点，可让 AI 使用全局变量工具保存你提供的 Cookie、Header 或 localStorage，并绑定目标域名。

![脚本编辑器：查看采集代码、参数定义并运行验证](docs/images/02-script-editor.png)

### 更新文档图片

截图脚本使用当前前端、隔离的演示 API 响应和独立浏览器上下文，不连接真实业务 API，不创建平台记录，也不访问示例目标网站。只需安装后端依赖与 Chromium，并启动前端，然后在项目根目录运行：

```bash
backend/venv/bin/python backend/scripts/capture_readme.py
# 前端使用其他端口时：
# backend/venv/bin/python backend/scripts/capture_readme.py --base-url http://127.0.0.1:5174
```

图片保存到 `docs/images/`。更新前端界面或品牌后，可重新生成并检查这些图片。

## 开发检查

```bash
# backend 目录；浏览器测试需已安装 Chromium
./venv/bin/python -m pytest tests/ -q

# frontend 目录
npm run build
npm run test:unit -- --run
```

新增模型或修改模型后，运行 `backend/scripts/gen_mysql_ddl.py` 更新 DDL。更多开发约定以 AGENTS.md 为准。

## 脚本参数与全局配置

脚本编辑器使用数字、布尔和密码控件；调试参数留空时使用默认值，运行前自动保存当前编辑内容。排队任务保存代码与运行配置快照，后续编辑不影响已提交任务。页面默认真实输入运行，Mock 仅保留旧 API 的显式兼容。

全局变量可按名称、域名和类型筛选。列表不返回明文；编辑默认保留原值，可主动读取、替换或清空。作用域支持域名、子域及完整网页 URL（保存为主机名并忽略端口），运行输入中的 url 优先于脚本默认 URL。覆盖顺序为运行输入 > 具体域 > 父域 > 通用配置；localStorage 在目标页面脚本执行前写入。

## 浏览器与客户端配置

探索、试跑、正式执行、录制和账号绑定统一使用 Playwright Chromium。执行脚本仍使用 Playwright 的 `page`、`context` 和 `browser`。在管理端「浏览器代理」配置客户端的网络代理、身份和窗口模式，保存后对新启动的浏览器生效。

## 低负载采集流程

探索、录制、试跑和正式任务共用浏览器上下文初始化，Cookie、Header 与首屏 localStorage 的注入方式一致。在同一个任务中复用 context 和 page，避免重复登录、清空 Cookie 或逐条重新启动浏览器。任务之间不自动共享用户凭证快照，登录态以平台按域名配置为准。

内置 `page.goto/reload/go_back/go_forward` 具有主动访问保护：同一 hostname 跨 MCP、worker 和子进程共享访问间隔（默认 2 秒），单次执行最多 50 次主动操作，排队超过 30 秒就失败。等待默认使用 `domcontentloaded`，显式设置的 `wait_until` 保留；字段仍需等待选择器。不同子域独立计数。协调状态位于忽略跟踪的 `backend/storage/traffic/state.sqlite3`，只保存域名与时间，不依赖向脚本传递数据库/Redis 凭证。该机制只适用于共享该存储目录的单机进程。

主导航或已访问域的 XHR/fetch 返回 401/403/429/503 时停止采集；遵守 `Retry-After` 秒数或 HTTP 日期，并至少冷却 300 秒。明确的验证/拒绝页面标题同样停止，避免把验证页保存成结果。不会自动重跑脚本、跨站跳转 API 或解验证码；更换账号/代理不会解除域名冷却。标题检测是启发式，不能识别所有验证页面。

MCP 已内置这些创作约定，脚本可使用 `COLLECT`：

```python
await page.goto(START_URL)
await page.locator("article").first.wait_for()
OUTPUTS["items"] = await page.locator("article").all_inner_texts()

# 点击翻页/主动滚动会触发页面自身请求，显式遵守节流并检查响应。
# 在有最大页数、去重和无新增即停条件的循环中使用：
# await COLLECT.before_action(page)
# await page.get_by_role("button", name="下一页").click()
# await page.locator("目标字段").wait_for()
# await COLLECT.check(page)

# 已确认且获得授权的 JSON GET：复用当前上下文的 Cookie/Headers、节流与预算。
# data = await COLLECT.fetch_json("https://example.com/api/items", params={"page": 1})
# links = COLLECT.unique_urls(hrefs, page.url)
```

页面自身的资源加载、原生 `context.request`、`evaluate` 中的网络请求和自建浏览器不受主动操作节流；浏览器缓存和正常资源加载保持原生行为，不做全量路由拦截。使用上述入口、批量提取已有数据、限定分页范围并去重，减少重复请求。MCP 页面与健康接口展示当前策略；配置项见 `.env.example` 的 `COLLECTION_*`，修改后重启服务（Redis 模式还需重启唯一 worker）。
