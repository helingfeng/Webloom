"""使用真实前端与隔离演示响应生成 README 截图，不写入平台或读取业务数据。

先启动前端，再在项目根目录运行：
backend/venv/bin/python backend/scripts/capture_readme.py
"""

import argparse
import asyncio
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.mcp import mcp
from app.engine.browser import BrowserOptions

ROOT = Path(__file__).resolve().parents[2]
STAMP = "2026-11-13T10:00:00"
BOOKS_URL = "https://books.toscrape.com/"
SCRIPT = {
    "id": 1, "workspace_id": 1, "name": "图书目录采集", "start_url": BOOKS_URL,
    "description": "批量采集当前页的图书名称、价格、库存状态与详情链接。",
    "inputs": [
        {"name": "url", "type": "string", "description": "图书列表页地址", "default": BOOKS_URL, "required": True},
        {"name": "limit", "type": "number", "description": "最多采集条数", "default": 20, "required": False},
    ],
    "outputs": [{"name": "items", "description": "图书名称、价格、库存状态与详情链接列表"}],
    "inherit_global": True, "run_mode": "manual",
    "created_at": STAMP, "updated_at": STAMP,
    "code": '''# 复用平台浏览器，按当前页批量读取，避免逐条访问详情。
await page.goto(START_URL, wait_until="domcontentloaded")
await page.locator("article.product_pod").first.wait_for()

limit = max(1, min(int(INPUTS.get("limit", 20)), 20))
OUTPUTS["items"] = await page.locator("article.product_pod").evaluate_all(
    """(cards, limit) => cards.slice(0, limit).map(card => ({
        title: card.querySelector("h3 a").title,
        price: card.querySelector(".price_color").textContent.trim(),
        availability: card.querySelector(".availability").textContent.trim(),
        url: card.querySelector("h3 a").href
    }))""",
    limit,
)
OUTPUTS["items"] = list({item["url"]: item for item in OUTPUTS["items"]}.values())
print(f"已采集 {len(OUTPUTS['items'])} 条图书数据")''',
}
async def capture(base_url: str, output: Path):
    origin = urlsplit(base_url)
    tools = await mcp.list_tools()
    mcp_status = {
        "server_name": mcp.name, "transport": "streamable-http",
        "endpoint": {"direct": "http://127.0.0.1:8000/mcp", "proxied": "http://127.0.0.1:5173/mcp"},
        "tool_count": len(tools), "tools": [{"name": t.name, "description": t.description, "input_schema": t.inputSchema} for t in tools],
        "client_config": {
            "mcp_servers_json": {"mcpServers": {mcp.name: {"url": "http://127.0.0.1:8000/mcp"}}},
            "claude_cli_command": f"claude mcp add --transport http {mcp.name} http://127.0.0.1:8000/mcp",
            "trae_cli_command": f"trae-cli mcp add-json {mcp.name} '{{\"type\":\"http\",\"url\":\"http://127.0.0.1:8000/mcp\"}}'",
        },
        "collection_policy": {"min_interval_seconds": 2, "cooldown_seconds": 300, "max_requests": 50, "max_wait_seconds": 30},
        "browser": BrowserOptions().public_status(),
    }
    pages = lambda items: {"items": items, "total": len(items)}
    fixtures = {
        "/api/workspaces": [{"id": 1, "name": "演示空间", "description": "README 界面示例", "created_at": STAMP, "updated_at": STAMP}],
        "/api/scripts": [SCRIPT], "/api/scripts/1": SCRIPT,
        "/api/executions": pages([]), "/api/mcp/status": mcp_status,
        "/api/account-bindings": [],
    }
    problems = []

    async def handle(route):
        url = urlsplit(route.request.url)
        if url.scheme not in ("http", "https"):
            await route.continue_()
        elif (url.scheme, url.netloc) != (origin.scheme, origin.netloc):
            problems.append("意外的外部请求：" + url.netloc)
            await route.abort()
        elif url.path.startswith("/api/"):
            if route.request.method == "GET" and url.path in fixtures:
                await route.fulfill(json=fixtures[url.path])
            elif route.request.method == "POST" and url.path == "/api/code/validate":
                await route.fulfill(json={"errors": []})
            else:
                problems.append(f"未定义演示响应：{route.request.method} {url.path}")
                await route.fulfill(status=501, json={"detail": "截图模式禁止访问真实 API"})
        else:
            await route.continue_()

    output.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(viewport={"width": 1440, "height": 960}, device_scale_factor=1, locale="zh-CN", timezone_id="Asia/Shanghai", color_scheme="light", reduced_motion="reduce")
            await context.route("**/*", handle)
            page = await context.new_page()
            page.on("pageerror", lambda error: problems.append(str(error)))

            async def go(path):
                await page.goto(base_url + path, wait_until="networkidle")
                await page.evaluate("document.fonts.ready")

            async def save(name):
                await page.screenshot(path=str(output / name), animations="disabled", caret="hide")
                print(name)

            await page.set_viewport_size({"width": 1440, "height": 1120})
            await go("/mcp")
            await page.get_by_role("heading", name="MCP 服务", exact=True).wait_for()
            await page.get_by_text("webloom", exact=True).first.wait_for()
            await save("01-mcp-connection.png")

            await page.set_viewport_size({"width": 1440, "height": 960})
            await go("/scripts/1")
            await page.locator(".monaco-editor .view-lines").wait_for()
            await page.get_by_text("已采集", exact=False).first.wait_for()
            await save("02-script-editor.png")

            if problems:
                raise RuntimeError("\n".join(problems))
        finally:
            await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/images")
    args = parser.parse_args()
    asyncio.run(capture(args.base_url.rstrip("/"), args.output))
