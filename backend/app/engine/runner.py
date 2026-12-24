import asyncio
import ast
import json
import os
import sys
import time
import uuid
from dataclasses import replace
from typing import Callable
from pathlib import Path
from urllib.parse import urlparse
from app.models.script import Script
from app.config import settings
from app.engine.parameters import effective_start_url
from app.engine.media_scan import PUBLIC_DEEP_ACTION_LIMIT, PUBLIC_DEEP_TIMEOUT, public_deep_execution


SCRIPT_TEMPLATE = """import asyncio
import json
import os
from playwright.async_api import expect
from app.engine.browser import BROWSER_ENGINE, BrowserOptions, managed_browser
from app.engine.collection import CollectionPolicy, create_collection_context

INPUTS = json.loads(os.environ.get("ATP_INPUTS", "{}"))
MEDIA_SCAN = json.loads(os.environ.get("ATP_MEDIA_SCAN", "{}"))
GLOBAL_HEADERS = json.loads(os.environ.get("ATP_GLOBAL_HEADERS", "{}"))
GLOBAL_VARS = json.loads(os.environ.get("ATP_GLOBAL_VARS", "{}"))
GLOBAL_LOCAL_STORAGE = json.loads(os.environ.get("ATP_GLOBAL_LOCAL_STORAGE", "{}"))
GLOBAL_COOKIES = json.loads(os.environ.get("ATP_GLOBAL_COOKIES", "[]"))
DATA_VIEWS = json.loads(os.environ.get("ATP_DATA_VIEWS", "{}"))
# 单行便捷访问：DATA_VIEWS_ONE["slug"] 取首行对象；结果为空时为 None；失败视图保留 {"_error": ...}
DATA_VIEWS_ONE = {
    _slug: (rows[0] if isinstance(rows, list) and rows else rows)
    for _slug, rows in DATA_VIEWS.items()
}
START_URL = os.environ.get("ATP_START_URL", "")
OUTPUTS = {}

async def main():
    browser_options = BrowserOptions.from_subprocess_env()
    browser_options = await browser_options.resolve_identity()
    print("[browser] " + BROWSER_ENGINE)
    async with managed_browser(browser_options) as browser:
        context, COLLECT = await create_collection_context(
            browser, CollectionPolicy.from_env(),
            browser_options=browser_options,
            headers=GLOBAL_HEADERS, cookies=GLOBAL_COOKIES,
            local_storage=GLOBAL_LOCAL_STORAGE, start_url=START_URL,
            timeout=__TIMEOUT__,
        )
        page = await context.new_page()
        if MEDIA_SCAN:
            scan_label = "增量查新" if MEDIA_SCAN["mode"] == "incremental" else "历史深扫"
            print("[works] " + scan_label + "，本次页数预算 " + str(MEDIA_SCAN["page_limit"]))

        # 实时画面：CDP screencast 持续截帧写入临时文件，供前端轮询展示
        _frame_path = os.environ.get("ATP_FRAME_FILE", "")
        if _frame_path:
            try:
                import base64 as _b64
                _cdp = await context.new_cdp_session(page)
                await _cdp.send(
                    "Page.startScreencast",
                    {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 800},
                )
                def _on_frame(event):
                    try:
                        with open(_frame_path, "wb") as _f:
                            _f.write(_b64.b64decode(event["data"]))
                        # 必须 ack 才会推送下一帧
                        asyncio.get_running_loop().create_task(
                            _cdp.send(
                                "Page.screencastFrameAck",
                                {"sessionId": event["sessionId"]},
                            )
                        )
                    except Exception:
                        pass
                _cdp.on("Page.screencastFrame", _on_frame)
                print("[live] Screencast started: " + _frame_path)
            except Exception as _e:
                print("[live] Screencast unavailable: " + str(_e))

__USER_CODE__

        await COLLECT.finish(page)


if __name__ == "__main__":
    asyncio.run(main())
    print("__ATP_OUTPUTS__" + json.dumps(OUTPUTS))
"""


def render_script_code(code: str) -> str:
    return SCRIPT_TEMPLATE.replace("__TIMEOUT__", str(settings.playwright_timeout)).replace(
        "__USER_CODE__", "\n".join("        " + line for line in code.splitlines())
    )


def validate_script_code(code: str) -> dict:
    """编译真实运行模板，能发现顶层 await、缩进以及 return 等上下文错误。"""
    if not code.strip():
        raise ValueError("脚本代码不能为空")
    try:
        compile(render_script_code(code), "<fishcode-script>", "exec")
    except SyntaxError as exc:
        offset = SCRIPT_TEMPLATE.splitlines().index("__USER_CODE__")
        line = max(1, (exc.lineno or 1) - offset)
        raise ValueError(f"代码第 {line} 行: {exc.msg}") from exc
    tree = ast.parse(
        "async def main():\n" + "\n".join("    " + line for line in code.splitlines())
    )
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return {
        "valid": True,
        "uses_data_views": bool(names & {"DATA_VIEWS", "DATA_VIEWS_ONE"}),
    }


class ScriptExecutionError(RuntimeError):
    """脚本执行失败，携带子进程完整日志（含 traceback / 断言原因）"""

    def __init__(self, message: str, logs: str = ""):
        super().__init__(message)
        self.logs = logs


def _extract_error_line(logs: str) -> str:
    """从子进程日志中提取最后的异常行（如 AssertionError: xxx）作为失败原因摘要"""
    lines = [line.strip() for line in logs.splitlines() if line.strip()]
    for line in reversed(lines):
        if "Error" in line or "Exception" in line or "CollectionStopped:" in line:
            return line
    return ""


def _split_browser_inputs(
    input_defs: list[dict], inputs: dict
) -> tuple[dict[str, str], dict[str, str], list[dict]]:
    """按输入变量定义拆出 header / localStorage / cookie 三类浏览器注入项。

    变量名即注入名（Header 名 / localStorage 键 / cookie 名），运行值作为其值。
    """
    type_by_name = {
        d.get("name"): d.get("type") for d in (input_defs or []) if d.get("name")
    }
    headers: dict[str, str] = {}
    local_storage: dict[str, str] = {}
    cookies: list[dict] = []
    for name, value in (inputs or {}).items():
        var_type = type_by_name.get(name)
        if var_type == "header":
            headers[name] = str(value)
        elif var_type == "localStorage":
            local_storage[name] = str(value)
        elif var_type == "cookie":
            cookies.append({"name": name, "value": str(value)})
    return headers, local_storage, cookies


async def execute_script_code(
    script: Script,
    inputs: dict,
    execution_id: int,
    log_callback: Callable[[str], None] | None = None,
    global_headers: dict[str, str] | None = None,
    global_vars: dict[str, str] | None = None,
    global_local_storage: dict[str, str] | None = None,
    global_cookies: list[dict] | None = None,
    data_views: dict | None = None,
    capture_frames: bool = True,
    media_scan: dict | None = None,
) -> tuple[str, dict]:
    # 输入变量中的 header/localStorage/cookie 注入浏览器，同名时覆盖全局变量（输入优先）
    input_headers, input_local_storage, input_cookies = _split_browser_inputs(
        script.inputs, inputs
    )
    merged_headers = {
        k: v
        for k, v in (global_headers or {}).items()
        if k.lower() not in {name.lower() for name in input_headers}
    }
    merged_headers.update(input_headers)
    merged_local_storage = {**(global_local_storage or {}), **input_local_storage}
    start_url = effective_start_url(script.start_url, inputs)
    cookie_host = urlparse(start_url).hostname or ""
    if input_cookies and cookie_host:
        # cookie 域取起始 URL host（去端口）；与全局 cookie 同名时输入优先
        input_names = {c["name"] for c in input_cookies}
        merged_cookies = [
            c for c in (global_cookies or []) if c.get("name") not in input_names
        ]
        merged_cookies.extend(
            {"name": c["name"], "value": c["value"], "domain": cookie_host, "path": "/"}
            for c in input_cookies
        )
    else:
        merged_cookies = list(global_cookies or [])

    from app.services.browser_setting_service import get_browser_options

    browser_options = await get_browser_options()
    browser_options = await browser_options.resolve_identity()
    full_code = render_script_code(script.code)
    run_file = settings.executions_dir / f"run_{execution_id}_{uuid.uuid4().hex}.py"
    run_file.write_text(full_code, encoding="utf-8")

    policy = settings.collection_policy()
    timeout = settings.script_execution_timeout
    if public_deep_execution(media_scan):
        policy = replace(policy, max_requests=PUBLIC_DEEP_ACTION_LIMIT)
        timeout = PUBLIC_DEEP_TIMEOUT

    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2])
        + (
            os.pathsep + os.environ["PYTHONPATH"]
            if os.environ.get("PYTHONPATH")
            else ""
        ),
        **browser_options.to_subprocess_env(),
        **policy.to_env(),
        "ATP_INPUTS": json.dumps(inputs),
        "ATP_MEDIA_SCAN": json.dumps(media_scan or {}),
        "ATP_GLOBAL_HEADERS": json.dumps(merged_headers),
        "ATP_GLOBAL_VARS": json.dumps(global_vars or {}),
        "ATP_GLOBAL_LOCAL_STORAGE": json.dumps(merged_local_storage),
        "ATP_GLOBAL_COOKIES": json.dumps(merged_cookies),
        "ATP_DATA_VIEWS": json.dumps(data_views or {}),
        "ATP_START_URL": start_url,
        # 实时画面：模板内 CDP screencast 持续截帧写入该文件，供前端轮询展示
        "ATP_FRAME_FILE": (
            str(settings.executions_dir / f"frame_{execution_id}.jpg")
            if capture_frames
            else ""
        ),
        "PYTHONUNBUFFERED": "1",
    }

    logs: list[str] = []

    async def read_stream(stream, prefix: str):
        while True:
            try:
                line = await stream.readline()
            except Exception:
                break
            if not line:
                break
            text = line.decode("utf-8", errors="replace")
            log_line = f"{prefix}{text}"
            logs.append(log_line)
            if log_callback and not text.startswith("__ATP_OUTPUTS__"):
                log_callback(log_line)

    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(run_file),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            # 默认 StreamReader 行限制 64KB；__ATP_OUTPUTS__ 大结果（如整页作品数据）会超限导致输出丢失
            limit=16 * 1024 * 1024,
        )

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    read_stream(process.stdout, ""),
                    read_stream(process.stderr, ""),
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise ScriptExecutionError("Script execution timed out", "".join(logs))

        except asyncio.CancelledError:
            process.kill()
            await process.wait()
            raise

        return_code = await process.wait()
        full_logs = "".join(logs)

        if return_code != 0:
            reason = _extract_error_line(full_logs)
            message = f"Script exited with code {return_code}"
            if reason:
                message += f": {reason}"
            raise ScriptExecutionError(message, full_logs)

        outputs = _parse_outputs(full_logs)
        return full_logs, outputs
    finally:
        # 运行文件用后即删（成功/失败/超时统一清理），防止临时目录无限堆积
        run_file.unlink(missing_ok=True)


def cleanup_execution_temp_files(execution_id: int) -> None:
    """清理某次执行的全部临时产物（运行脚本 + 实时画面帧）；幂等可重复调用"""
    for path in settings.executions_dir.glob(f"run_{execution_id}_*.py"):
        path.unlink(missing_ok=True)
    frame = settings.executions_dir / f"frame_{execution_id}.jpg"
    frame.unlink(missing_ok=True)


def cleanup_orphan_execution_files(max_age_seconds: int = 24 * 3600) -> None:
    """本地执行器和 Redis worker 共用的临时文件清扫。"""
    if not settings.executions_dir.exists():
        return
    cutoff = time.time() - max_age_seconds
    for path in settings.executions_dir.iterdir():
        is_temp = (
            path.name.startswith("run_") and path.suffix == ".py"
        ) or path.name.startswith("frame_")
        if is_temp and path.is_file():
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:
                pass


def _parse_outputs(text: str) -> dict:
    marker = "__ATP_OUTPUTS__"
    for line in text.splitlines():
        idx = line.find(marker)
        if idx != -1:
            json_str = line[idx + len(marker) :]
            try:
                return json.loads(json_str)
            except json.JSONDecodeError:
                return {"_raw_output": json_str}
    return {}
