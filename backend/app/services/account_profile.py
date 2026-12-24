"""识别扫码窗口中已由平台页面加载的当前账号资料。"""

import asyncio
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Error as PlaywrightError, Response


@dataclass(frozen=True)
class AccountProfile:
    account_id: str | None = None
    account_name: str = ""

    @property
    def complete(self) -> bool:
        return bool(self.account_id and self.account_name)


def normalize_profile(account_id: object, account_name: object) -> AccountProfile:
    identifier = str(account_id).strip() if type(account_id) in (str, int) else ""
    if (
        len(identifier) > 128
        or not identifier.isprintable()
        or any(char.isspace() for char in identifier)
        or identifier == "0"
    ):
        identifier = ""
    name = " ".join(account_name.split())[:255] if isinstance(account_name, str) else ""
    return AccountProfile(identifier or None, name)


@dataclass(frozen=True)
class ProfileEndpoint:
    host: str
    path: str
    success: tuple[str, bool | int]
    account: tuple[str, ...]
    id_field: str
    name_field: str
    method: str = "GET"
    login_field: str | None = None

    def read(self, payload: object) -> AccountProfile:
        if not isinstance(payload, dict):
            return AccountProfile()
        key, expected = self.success
        value = payload.get(key)
        if type(value) is not type(expected) or value != expected:
            return AccountProfile()
        account = payload
        for key in self.account:
            nested = account.get(key)
            if not isinstance(nested, dict):
                return AccountProfile()
            account = nested
        if self.login_field and account.get(self.login_field) is not True:
            return AccountProfile()
        return normalize_profile(account.get(self.id_field), account.get(self.name_field))


PROFILE_ENDPOINTS = {
    "xiaohongshu_creator": ProfileEndpoint(
        "creator.xiaohongshu.com", "/api/galaxy/user/info", ("success", True),
        ("data",), "userId", "userName",
    ),
    "douyin_creator": ProfileEndpoint(
        "creator.douyin.com", "/web/api/media/user/info", ("status_code", 0),
        ("user",), "uid", "nickname",
    ),
    "douyin": ProfileEndpoint(
        "www.douyin.com", "/aweme/v1/web/user/profile/self", ("status_code", 0),
        ("user",), "uid", "nickname",
    ),
    "bilibili_creator": ProfileEndpoint(
        "api.bilibili.com", "/x/web-interface/nav", ("code", 0),
        ("data",), "mid", "uname", login_field="isLogin",
    ),
    "weixin_channels": ProfileEndpoint(
        "channels.weixin.qq.com", "/cgi-bin/mmfinderassistant-bin/auth/auth_data", ("errCode", 0),
        ("data", "finderUser"), "finderUsername", "nickname", method="POST",
    ),
}


class AccountProfileCapture:
    def __init__(self, context: BrowserContext, platform: str):
        self.profile = AccountProfile()
        self._complete = asyncio.Event()
        endpoint = PROFILE_ENDPOINTS.get(platform)
        self.supported = endpoint is not None
        if endpoint is not None:
            async def observe(response: Response) -> None:
                await self._observe(response, endpoint)

            context.on("response", observe)

    async def _observe(self, response: Response, endpoint: ProfileEndpoint) -> None:
        url = urlsplit(response.url)
        if (
            url.scheme != "https"
            or url.hostname != endpoint.host
            or url.path.rstrip("/") != endpoint.path
            or response.request.method != endpoint.method
            or not response.ok
        ):
            return
        try:
            profile = endpoint.read(await response.json())
        except (PlaywrightError, ValueError):
            return
        if profile.account_id or (profile.account_name and not self.profile.account_id):
            if profile.complete or profile.account_id != self.profile.account_id:
                self.profile = profile
            if self.profile.complete:
                self._complete.set()
            else:
                self._complete.clear()

    async def wait(self, timeout: float) -> None:
        if self.supported and not self.profile.complete:
            try:
                await asyncio.wait_for(self._complete.wait(), timeout)
            except TimeoutError:
                pass
