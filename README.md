<img src="frontend/public/brand-mark.svg" width="72" height="72" alt="采织 Webloom Logo" />

# 采织 Webloom

**让网页信息，织成可用数据。**

Webloom 是面向本地单用户的网页采集平台。通过 MCP 连接 AI 客户端，用自然语言描述要采集的页面和字段，让客户端探索页面、编写并试跑 Playwright Python 脚本。保存后，你可以在本机重复运行脚本，查看结构化结果。需要让其他系统调用时，再到管理后台发布采集接口。

[快速启动](#快速启动) · [首次采集](#上手示例采集图书目录并发布接口) · [发布接口](#可选发布采集接口) · [进阶配置](#进阶配置)

> 只采集获准访问和使用的数据。脚本能执行任意 Python 代码，请先审查代码，并将管理端和 MCP 限制在可信环境内。

## 快速启动

准备 Python 3.13（推荐，含 venv 和 pip）、Node.js（`^22.18.0 || >=24.12.0`）和 npm。默认使用 SQLite 和本地执行器，无需 MySQL、Redis 或独立 worker。

打开两个 POSIX shell 终端，分别从仓库根目录开始。先在终端一安装后端和 Chromium，启动 API 与 MCP。下面的命令会保留已有的 `backend/.env`。

```bash
cd backend
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m playwright install chromium
test -e .env || cp .env.example .env
./venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

保持后端运行，在终端二启动前端。

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

| 检查入口 | 默认环境的预期结果 |
| --- | --- |
| [管理后台](http://127.0.0.1:5173/) | 能打开首页并进入「MCP 服务」 |
| [GET /api/health](http://127.0.0.1:8000/api/health) | JSON 包含 `"database": "sqlite"` 和 `"execution_backend": "local"` |

如果健康检查显示其他模式，先核对环境变量和 `backend/.env`。本地模式下，同一存储目录只能运行一个后端进程。

## 上手示例：采集图书目录并发布接口

确认你有权采集示例站点后再运行。也可以换成自己的授权目录页，同时调整提示词和后文请求中的地址。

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
试跑通过后保存脚本，告诉我 script_id、输入参数和验证结果，不发布接口。
```

检查试跑返回的 `items`。有图书的页面应返回非空列表，最多 20 条，每条都有 `title`、`price`、`availability` 和 `url`，详情链接不重复。若字段缺失，请让客户端重新检查页面并试跑。

试跑不生成持久执行记录。拿到 `script_id` 后，在「脚本管理」重新打开脚本，进入「调试运行」，填写示例网址和数字 `20`，点击「保存并运行」。在执行面板查看结构化结果，失败时展开执行日志定位原因。

![脚本编辑器中的参数、代码与调试入口](docs/images/02-script-editor.png)

**只需要本地脚本，到这里就完成了。**

## 可选发布采集接口

1. 打开「开放平台 → 开放应用」，创建调用方应用，保存其 App Key 和 App Secret。
2. 在脚本列表点击「发布接口」，或打开「开放平台 → 采集接口 → 发布采集接口」。
3. 选择已验证的脚本，填写接口名称，将接口标识设为 `book-catalog`，选择刚创建的授权应用，点击「保存并发布」。接口标识发布后不可修改。
4. 点击接口的「接入 / 调试」查看参数契约、cURL/Python 示例，或在「在线调试」提交任务。接口参数来自绑定脚本的输入定义。

在线调试会创建真实任务。发布和授权只能在管理后台完成。修改绑定脚本会影响后续提交的任务。

![发布采集接口：选择脚本、设置稳定标识并授权调用应用](docs/images/03-publish-collector.png)

### 提交任务

发布后，调用地址为 `POST /open/v1/collectors/{slug}/runs`。在同一终端运行以下示例，将占位符替换为获授权应用的凭证。实际集成时从服务端安全注入凭证，避免写入代码或命令历史。

```bash
base='http://127.0.0.1:8000'
auth='Authorization: Bearer <APP_KEY>.<APP_SECRET>'
curl -i -X POST "$base/open/v1/collectors/book-catalog/runs" \
  -H "$auth" -H 'Content-Type: application/json' \
  --data '{"inputs":{"url":"https://books.toscrape.com/","limit":20},"wait_seconds":0}'
```

保存响应中的 `execution_id`、`result_url` 和 `data_url`。HTTP 202 表示任务尚未结束，按响应头 `Retry-After` 等待后再查询。HTTP 200 表示任务已经结束，仍需检查 `status`。请求被拒绝时查看 `detail`。

### 查询状态

使用提交任务的同一应用访问 `result_url`。把下面的 1001 换成返回的 `execution_id`。

```bash
execution_id=1001
curl -i -H "$auth" "$base/open/v1/tasks/$execution_id?wait_seconds=20"
```

- `pending` 或 `running` 时继续查询。提交和查询的 `wait_seconds` 均为 0–20 秒。设置总等待上限，超时后保留任务 ID，稍后继续查询，避免重复提交。
- `failed` 时读取 `error`，在「开放平台 → 采集任务与数据」打开对应任务查看执行日志。
- `finished=true` 且 `status=success` 时，读取完整 `outputs` 或按下面的方式分页。

### 分页读取图书

```bash
curl -H "$auth" "$base/open/v1/tasks/$execution_id/data?field=items&skip=0&limit=10"
```

这里的 `data_url` 加上了三个查询参数。`field=items` 选择脚本声明的输出，`skip` 指定跳过的行数，`limit` 控制每页行数（1–1000）。脚本输入的 `limit=20` 则控制采集条数。

响应中 `columns` 是列名，`items` 是本页数据，`total` 是总行数。每次把 `skip` 加上本页实际行数，达到 `total` 或遇到空页即停止。例如首批读到 10 行且还有数据，下一次使用 `skip=10`。

![后台任务详情中的结果表格和日志](docs/images/04-collection-results.png)

也可以打开[独立调用体验页](http://127.0.0.1:5173/collection-portal)，输入应用凭证后提交任务、查看历史结果和下载数据。刷新页面会清除凭证。

![调用体验页的参数表单和结果预览](docs/images/05-calling-portal.png)

新集成使用 `/open/v1/collectors` 和 `/open/v1/tasks`。旧版 `/open/api/v1/collect/*` 仅供兼容。幂等重试、签名认证、CSV 导出与授权范围详见[采集接口接入指南](docs/collector-platform.md)。

## 进阶配置

配置项见 [backend/.env.example](backend/.env.example)。修改 `backend/.env` 后重启相关进程。数据库与任务执行模式可以独立选择。

| 场景 | 操作 |
| --- | --- |
| 仅使用 MCP | 停止完整后端，在 `backend` 下运行 `./venv/bin/python -m uvicorn app.mcp_main:app --host 127.0.0.1 --port 8000` |
| 使用 MySQL | 准备数据库并将 `DATABASE_URL` 设为 `mysql+aiomysql://` 开头的连接串。切换配置不会自动迁移 SQLite 数据 |
| 使用 Redis 队列 | 配置 `EXECUTION_BACKEND=redis` 与 `REDIS_URL`，在 `backend` 下另开终端运行 `./venv/bin/python -m app.worker`。单机只运行一个 worker，任务停在排队状态时检查健康响应的 `queue.worker_alive` |

### 参数与登录态

只传脚本声明的输入，数字和布尔值使用 JSON 原生类型。显式输入覆盖默认值，非空 `INPUTS.url` 优先于脚本起始地址，并决定 Cookie 和全局配置的域名匹配。

启用继承时，全局配置按通用、父域、具体域依次合并，同名浏览器输入优先。将获授权的 Cookie、Header 和 localStorage 绑定到具体域名，更新后重新打开探索会话。普通全局变量通过 `GLOBAL_VARS` 读取。

### 浏览器与低负载采集

默认使用 Playwright Chromium。已有 CloakBrowser 授权的用户可配置本机许可证或使用已有登录缓存，在「MCP 服务」切换引擎。切换对新启动的浏览器生效，授权失败时不会自动回退。

同一主机的受控操作默认间隔 2 秒，单次采集预算为 50 次，可通过 `COLLECTION_MIN_INTERVAL_SECONDS` 和 `COLLECTION_MAX_REQUESTS` 调整。主动翻页前调用 `await COLLECT.before_action(page)`，页面更新后调用 `await COLLECT.check(page)`。设置页数上限，去重后无新增就停止。自建浏览器上下文和原生网络请求不会自动受到全部限制。

## 安全与责任

- 遵守目标站点规则、授权范围和适用法律。遇到登录限制、验证页面或限流时停止，遵守冷却时间，不绕过访问控制。
- 对外接入使用 HTTPS 和网关，仅开放必要的 `/open` 路由、调用体验页和静态资源。管理 API、MCP、数据库留在内网。`GET /api/data/{slug}` 数据视图无需鉴权，避免包含敏感数据。
- 仅保存必要数据，限制数据库、备份和导出文件的访问，按保留期限清理。分享日志、截图和示例前移除凭证及业务数据。使用者应自行确认采集、存储和分发权限。

## 开发与贡献

完成安装后，在对应目录执行项目检查。后端浏览器测试需要 Chromium。

| 工作目录 | 命令 |
| --- | --- |
| `backend` | `./venv/bin/python -m pytest tests/ -q` |
| `frontend` | `npm run build` 和 `npm run test:unit -- --run` |

开发约定见 [AGENTS.md](AGENTS.md)。提交 [Issue](https://github.com/helingfeng/Webloom/issues) 时附上版本、复现步骤和脱敏日志。欢迎通过 [Pull Request](https://github.com/helingfeng/Webloom/pulls) 提交代码或文档，并说明改动目的和验证结果。

本项目采用 [MIT License](LICENSE)，请保留版权及许可声明。第三方组件遵循各自的许可条款。
