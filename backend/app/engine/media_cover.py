"""从平台作品响应提取可直接显示的封面链接。"""

from collections.abc import Iterable
from urllib.parse import urlsplit


COVER_KEYS = (
    "cover_url", "coverUrl", "cover", "coverInfo", "cover_info",
    "origin_cover", "static_cover", "poster", "pic", "thumbnail",
    "thumbUrl", "thumb_url", "thumb", "poster_url", "thumbnail_url",
)
_IMAGE_URL_KEYS = (
    "url_default", "urlDefault", "url_list", "urlList", "url", "src",
    "url_pre", "urlPre", "img_src", "imgSrc", "imageUrl",
)


def _image_url(value: object) -> str:
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("//") and not value.startswith("///"):
            value = "https:" + value
        try:
            parsed = urlsplit(value)
            if (
                parsed.scheme in ("http", "https") and parsed.hostname
                and parsed.username is None and parsed.password is None
                and len(value) <= 2048 and not any(char.isspace() for char in value)
            ):
                return value
        except ValueError:
            pass
    elif isinstance(value, dict):
        return _first_image(value.get(key) for key in (*COVER_KEYS, *_IMAGE_URL_KEYS))
    elif isinstance(value, list):
        return _first_image(value)
    return ""


def _first_image(values: Iterable[object]) -> str:
    for value in values:
        if image := _image_url(value):
            return image
    return ""


def work_cover_url(item: dict) -> str:
    """优先使用显式封面，其次读取视频封面或图文首图。"""
    cover = _first_image(item.get(key) for key in COVER_KEYS)
    if cover:
        return cover
    video = item.get("video")
    if isinstance(video, dict):
        cover = _first_image(video.get(key) for key in COVER_KEYS)
        if cover:
            return cover
    desc = item.get("desc")
    if isinstance(desc, dict):
        media = desc.get("media") or []
        for entry in media:
            if isinstance(entry, dict):
                cover = _first_image(entry.get(key) for key in COVER_KEYS)
                if cover:
                    return cover
        if desc.get("mediaType") in (3, "3"):
            cover = _first_image(media)
            if cover:
                return cover
    cover = _first_image(item.get(key) for key in ("images", "image_list", "imageList", "draw", "pictures"))
    if cover:
        return cover
    # B 站图文的图片块位于 module_content。
    modules = item.get("modules")
    if isinstance(modules, list):
        for module in modules:
            content = module.get("module_content") if isinstance(module, dict) else None
            if not isinstance(content, dict):
                continue
            for paragraph in content.get("paragraphs") or []:
                picture = paragraph.get("pic") if isinstance(paragraph, dict) else None
                if isinstance(picture, dict):
                    cover = _image_url(picture.get("pics"))
                    if cover:
                        return cover
    return ""
