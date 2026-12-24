"""Bounded media collection with a conservative overlap check."""

from collections.abc import Iterable

MARKER = "from app.engine.media_scan import MediaScan"
PUBLIC_DEEP_WORK_LIMIT = 10_000
PUBLIC_DEEP_ACTION_LIMIT = 700
PUBLIC_DEEP_TIMEOUT = 2700


def public_deep_execution(options: dict | None) -> bool:
    return bool(options and options.get("public_deep") is True and options.get("mode") == "deep")


class MediaScan:
    def __init__(self, options: dict, page_limit: int):
        self.mode = options.get("mode", "manual")
        self.page_limit = int(options.get("page_limit", page_limit))
        self.max_seconds = options.get("max_seconds")
        self.work_limit = PUBLIC_DEEP_WORK_LIMIT if public_deep_execution(options) else None
        self.known = set(options.get("known_ids", ()))
        self._previous_tail: str | None = None
        self._overlap = 0
        self._ordered = True
        self._first_page = True
        self._last_page_ids: tuple[str, ...] = ()
        self.stopped = False

    def page(self, records: Iterable[tuple[str, str]]) -> bool:
        """Count distinct, chronologically ordered pages made entirely of known works."""
        rows = list(records)
        ids = tuple(work_id for work_id, _ in rows)
        if not ids or ids == self._last_page_ids:
            return self.stopped
        self._last_page_ids = ids
        times = [value for _, value in rows]
        ordered = bool(times) and all(times) and times == sorted(times, reverse=True)
        if not self._first_page:
            self._ordered = self._ordered and bool(ordered) and (
                self._previous_tail is None or times[0] <= self._previous_tail
            )
        self._first_page = False
        self._previous_tail = times[-1] if ordered else None
        if self.mode == "incremental" and ordered and self._ordered and self.known.issuperset(ids):
            self._overlap += 1
        else:
            self._overlap = 0
        self.stopped = self._overlap >= 2
        if self.stopped:
            print("[works] 连续两页均为已入库作品，结束本次增量采集")
        return self.stopped

    def result(self, complete: bool) -> dict:
        return {"complete": bool(complete or self.stopped)}
