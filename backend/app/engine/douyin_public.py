"""Collect a Douyin profile from responses already loaded by its public page."""

import asyncio
import re
from datetime import datetime
from time import monotonic
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.engine.media_cover import work_cover_url

PUBLIC_DOUYIN_MARKER = "from app.engine.douyin_public import collect_public_douyin"


def normalize_douyin_profile_url(value: str) -> str:
    try:
        url = urlsplit(value.strip())
        if (
            url.scheme == "https" and url.hostname in ("www.douyin.com", "douyin.com")
            and url.port in (None, 443) and url.username is None and url.password is None
        ):
            match = re.fullmatch(r"/user/([A-Za-z0-9_-]{16,200})/?", url.path)
            if match:
                return f"https://www.douyin.com/user/{match[1]}"
    except ValueError:
        pass
    raise ValueError("请输入抖音主站公开主页链接，例如 https://www.douyin.com/user/…")


def _secure_id(user: dict) -> str:
    return str(user.get("sec_uid") or user.get("sec_user_id") or "")


def _public_account(user: dict) -> dict:
    avatar = user.get("avatar_thumb") or {}
    urls = avatar.get("url_list") if isinstance(avatar, dict) else []
    return {
        "account_id": str(user.get("uid") or ""),
        "account_name": user.get("nickname") or "",
        "avatar_url": urls[0] if urls else "",
        "bio": user.get("signature"),
        "follower_count": user.get("follower_count"),
        "following_count": user.get("following_count"),
    }


def _public_work(raw: dict) -> dict | None:
    work_id = str(raw.get("aweme_id") or "")
    if not work_id:
        return None
    stats = raw.get("statistics") or {}
    images = raw.get("images") or []
    timestamp = raw.get("create_time")
    return {
        "work_id": work_id,
        "title": raw.get("desc"),
        "cover_url": work_cover_url(raw),
        "media_type": "图文" if images else "视频",
        "image_count": len(images),
        "create_time": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(timestamp, (int, float)) and timestamp > 0 else "",
        "url": f"https://www.douyin.com/video/{work_id}" if not images else f"https://www.douyin.com/note/{work_id}",
        **{name: stats.get(name) for name in (
            "play_count", "digg_count", "comment_count", "share_count", "collect_count"
        )},
    }


async def _visible_public_works(page, known_ids=()) -> list[dict]:
    cards = page.locator('[data-e2e="user-post-list"] a[href]')
    links = await cards.evaluate_all("""(links, knownIds) => {
        const known = new Set(knownIds);
        return links.flatMap(link => {
            const id = new URL(link.href).pathname.split('/').filter(Boolean).at(-1);
            if (!id || known.has(id)) return [];
            const image = link.querySelector('img');
            return {
                url: link.href,
                title: link.getAttribute('aria-label') || link.getAttribute('title') || image?.alt || '',
                cover_url: image?.currentSrc || image?.src || '',
            };
        });
    }""", list(known_ids))
    items = []
    for link in links:
        url = urlsplit(link["url"])
        match = re.fullmatch(r"/(video|note)/(\d+)/?", url.path)
        if url.hostname == "www.douyin.com" and match:
            items.append({
                "work_id": match[2], "title": link["title"], "cover_url": work_cover_url(link),
                "media_type": "图文" if match[1] == "note" else "视频",
                "url": f"https://www.douyin.com/{match[1]}/{match[2]}",
            })
    return items


_DETAIL_URL = (
    "https://www.douyin.com/aweme/v1/web/aweme/detail/?aweme_id={work_id}"
    "&aid=6383&device_platform=webapp&version_code=170400"
)


def _belongs_to_target(detail: dict, target: str) -> bool:
    author = detail.get("author") or {}
    if _secure_id(author) == target:
        return True
    coop = detail.get("cooperation_info") or {}
    return any(
        isinstance(creator, dict) and _secure_id(creator) == target
        for creator in (coop.get("co_creators") or [])
    )


async def _fetch_work_detail(page, collection, work_id: str, target: str) -> dict | None:
    """公开主页列表缺少统计的作品（如置顶/共创作品）用详情接口补全指标。"""
    await collection.before_action(page, url=f"https://www.douyin.com/video/{work_id}")
    data = await page.evaluate(
        """async (workId) => {
            const url = "/aweme/v1/web/aweme/detail/?aweme_id=" + encodeURIComponent(workId)
                + "&aid=6383&device_platform=webapp&version_code=170400";
            const response = await fetch(url, { credentials: "include" });
            let payload = null;
            try { payload = await response.json(); } catch (error) {}
            return { status: response.status, retryAfter: response.headers.get("retry-after") || "", payload };
        }""",
        work_id,
    )
    status = int(data.get("status") or 0)
    if status in (401, 403, 429, 503):
        await collection.check_response(SimpleNamespace(
            status=status, url=f"https://www.douyin.com/video/{work_id}",
            headers={"retry-after": data.get("retryAfter") or ""},
        ))
        return None
    payload = data.get("payload")
    if not isinstance(payload, dict) or payload.get("status_code", 0) != 0:
        return None
    detail = payload.get("aweme_detail")
    if not isinstance(detail, dict) or str(detail.get("aweme_id") or "") != work_id:
        return None
    if not _belongs_to_target(detail, target):
        return None
    return detail


async def collect_public_douyin(page, collection, profile_url: str, scan) -> dict:
    profile_url = normalize_douyin_profile_url(profile_url)
    target = profile_url.rsplit("/", 1)[-1]
    account = {}
    claimed = None
    profile_confirmed = False
    batches: asyncio.Queue = asyncio.Queue()
    listeners: set[asyncio.Task] = set()
    works = {}
    details = {}
    seen_batches: set[tuple[str, ...]] = set()
    deadline = monotonic() + scan.max_seconds if scan.max_seconds else float("inf")

    def accept_profile(user):
        nonlocal claimed, profile_confirmed
        if not isinstance(user, dict) or _secure_id(user) != target:
            return
        profile_confirmed = True
        account.update({key: val for key, val in _public_account(user).items() if val not in (None, "")})
        if type(user.get("aweme_count")) is int:
            claimed = user["aweme_count"]

    async def capture(response, path: str, requested_target: str):
        if not response.ok:
            try:
                await collection.check_response(response)
            except ValueError:
                # The collection guard persists the cooldown and raises on its next check.
                return
            return
        try:
            payload = await response.json()
        except Exception:
            return
        if not isinstance(payload, dict) or payload.get("status_code", 0) != 0:
            return
        if path.endswith("/profile/other"):
            accept_profile(payload.get("user"))
            return
        rows = payload.get("aweme_list")
        if not isinstance(rows, list):
            return
        page_items = []
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            author = raw.get("author") or {}
            if not isinstance(author, dict):
                continue
            author_target = _secure_id(author)
            co_creator = any(
                isinstance(creator, dict) and _secure_id(creator) == target
                for creator in ((raw.get("cooperation_info") or {}).get("co_creators") or [])
            )
            if author_target != target and not co_creator and (author_target or requested_target != target):
                continue
            if author_target == target and not account.get("account_id"):
                accept_profile(author)
            item = _public_work(raw)
            if item is not None:
                page_items.append(item)
                details.setdefault(item["work_id"], {}).update({
                    key: value for key, value in item.items() if value not in (None, "")
                })
        if page_items or (not rows and requested_target == target):
            keys = tuple(item["work_id"] for item in page_items)
            if keys not in seen_batches:
                seen_batches.add(keys)
                batches.put_nowait((page_items, payload.get("has_more") in (False, 0)))

    def observe(response):
        url = urlsplit(response.url)
        path = url.path.rstrip("/")
        is_profile = url.hostname == "www.douyin.com" and path == "/aweme/v1/web/user/profile/other"
        is_post = url.hostname in ("www.douyin.com", "www-hj.douyin.com") and path == "/aweme/v1/web/aweme/post"
        if url.scheme != "https" or not (is_profile or is_post):
            return
        requested_target = (parse_qs(url.query).get("sec_user_id") or [""])[0]
        if requested_target and requested_target != target:
            return
        task = asyncio.create_task(capture(response, path, requested_target))
        listeners.add(task)
        task.add_done_callback(listeners.discard)

    def on_target_page() -> bool:
        current = urlsplit(page.url)
        return current.hostname == "www.douyin.com" and current.path.rstrip("/") == f"/user/{target}"

    async def next_batch(seconds: int, *, include_dom: bool = False):
        for tick in range(seconds * 2):
            await collection.check(page)
            if not batches.empty():
                return batches.get_nowait()
            if include_dom and tick >= 4 and tick % 4 == 0 and profile_confirmed and on_target_page():
                visible = await _visible_public_works(page, works)
                if visible:
                    return visible, False
            if monotonic() >= deadline:
                break
            await page.wait_for_timeout(500)
        return None

    page.on("response", observe)
    exhausted = False
    pages = 0
    try:
        await page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
        batch = await next_batch(25, include_dom=True)
        if batch is None and not profile_confirmed:
            raise RuntimeError("抖音未返回可读取的公开主页资料或作品，请确认主页公开且当前网络可访问")
        for index in range(scan.page_limit):
            if batch is None:
                break
            items, exhausted = batch
            pages = index + 1
            works.update((item["work_id"], item) for item in items)
            print(f"[works] 第 {index + 1} 页，累计 {len(works)} 条公开作品")
            if scan.work_limit is not None and len(works) >= scan.work_limit:
                break
            if scan.page((item["work_id"], item.get("create_time", "")) for item in items) or exhausted or index + 1 >= scan.page_limit:
                break
            if batches.empty():
                if deadline - monotonic() < 18:
                    break
                cards = page.locator('[data-e2e="user-post-list"] a[href*="/video/"], [data-e2e="user-post-list"] a[href*="/note/"]')
                try:
                    await page.wait_for_function("""count => {
                        const list = document.querySelector('[data-e2e="user-post-list"]');
                        return list?.querySelectorAll('a[href*="/video/"], a[href*="/note/"]').length >= count;
                    }""", arg=max(1, min(18, len(works))), timeout=8000)
                    if batches.empty():
                        await collection.before_action(page)
                        await cards.last.scroll_into_view_if_needed(timeout=6000)
                except PlaywrightTimeoutError:
                    print("[works] 作品列表未完成渲染，保留已采集数据")
                    break
            batch = await next_batch(12, include_dom=True)
            if batch is None:
                print("[works] 滚动后未收到下一页，保留已采集数据")
        if not profile_confirmed:
            raise RuntimeError("抖音未返回可核对的公开账号资料，无法关联作品")
        if not works or (not exhausted and not scan.stopped and pages < scan.page_limit):
            if on_target_page():
                for item in await _visible_public_works(page, works):
                    works.setdefault(item["work_id"], item)
        if listeners:
            await asyncio.wait(listeners, timeout=2)
        await collection.check(page)
        for work_id, item in works.items():
            item.update(details.get(work_id, {}))
        # 列表接口未带统计的作品（置顶/共创等）补查详情，最多补到时间预算用完。
        missing_ids = [
            work_id for work_id, item in works.items()
            if item.get("digg_count") is None and item.get("play_count") is None
        ]
        for work_id in missing_ids:
            if monotonic() >= deadline - 18 or scan.stopped:
                break
            try:
                detail = await _fetch_work_detail(page, collection, work_id, target)
            except ValueError:
                break
            if detail is None:
                continue
            item = _public_work(detail)
            if item is None:
                continue
            merged = {key: value for key, value in item.items() if value not in (None, "")}
            works[work_id].update(merged)
            details.setdefault(work_id, {}).update(merged)
        if not works and claimed != 0:
            exhausted = False
            print("[works] 已读取公开账号资料，抖音本次未返回可读取的作品列表")
        if type(claimed) is int and claimed >= 0 and len(works) == claimed:
            exhausted = True
        limited = scan.work_limit is not None and len(works) >= scan.work_limit
        if limited:
            works = dict(list(works.items())[:scan.work_limit])
        report = scan.result(exhausted and (not limited or claimed == len(works)))
        if limited and not report["complete"]:
            report["stop_reason"] = "work_limit"
            print(f"[works] 已达到单次深扫 {scan.work_limit} 条作品上限")
        elif not report["complete"]:
            if deadline - monotonic() < 18:
                report["stop_reason"] = "time_budget"
                print("[works] 本轮运行时间已接近上限，保存已采集作品")
            elif pages >= scan.page_limit:
                report["stop_reason"] = "page_budget"
                print(f"[works] 已达单轮页数预算（{pages} 页），本次为部分采集")
            else:
                report["stop_reason"] = "list_unavailable"
        return {
            "public_profile_url": profile_url,
            "public_work_list_unavailable": bool(not works and claimed and not exhausted),
            "account": account, "items": list(works.values()), "total": len(works),
            "account_total": claimed, "_media_scan": report,
        }
    finally:
        page.remove_listener("response", observe)
        for task in list(listeners):
            task.cancel()
        await asyncio.gather(*listeners, return_exceptions=True)
