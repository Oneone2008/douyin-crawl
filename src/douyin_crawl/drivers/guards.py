"""在不修改 MediaCrawler 源码文件的前提下，给运行中的类打补丁。

上游 media_platform/douyin/core.py 会把小于一页（10 条）的
CRAWLER_MAX_NOTES_COUNT 抬到 10，否则搜索循环一页都不会跑。
因此不能靠把上限保持为 3 来限流；必须在下载媒体和拉评论时按
max_posts 截断。多余搜索结果仍可写入 raw。

MediaCrawler 拉取楼中楼时没有每帖上限，必须在 get_sub_comments
上截断，避免一次试爬膨胀。

get_comments 只捕获 DataFetchError，httpx.ConnectError 会变成
未等待的 asyncio 异常且退出码仍为 0。这里把这类异常记下并写日志。
"""

from __future__ import annotations

import logging
from typing import Any

from douyin_crawl.crawl_failures import classify_exc_type, failure_record, format_failure_log
from douyin_crawl.envnames import MC_MAX_NOTES, MC_MAX_SUB_COMMENTS, env_get

logger = logging.getLogger("douyin_crawl.guards")


def allowed_aweme_ids(tracker: dict, aweme_id: str, max_posts: int) -> bool:
    """按首次出现的顺序，只允许前 max_posts 个作品 id。"""

    if not aweme_id:
        return False
    allowed = tracker.setdefault("ids", [])
    if aweme_id in allowed:
        return True
    if len(allowed) >= max_posts:
        return False
    allowed.append(aweme_id)
    return True


def attach_aweme_quota(crawler_cls: type, max_posts: int) -> tuple[bool, str]:
    """限制 download_media / batch_get_note_comments 只处理前 max_posts 条。"""

    if max_posts < 1:
        return False, "max_posts 无效"
    download = getattr(crawler_cls, "download_media", None)
    batch = getattr(crawler_cls, "batch_get_note_comments", None)
    if not callable(download) or not callable(batch):
        return False, "DouYinCrawler 缺少 download_media 或 batch_get_note_comments，无法在编排层拦截超采"

    async def download_media(self, aweme_item, *args, **kwargs):
        tracker = _tracker(self)
        aweme_id = ""
        if isinstance(aweme_item, dict):
            aweme_id = str(aweme_item.get("aweme_id") or aweme_item.get("awemeId") or "")
        if not allowed_aweme_ids(tracker, aweme_id, max_posts):
            logger.info("跳过超出 max_posts=%s 的作品媒体: %s", max_posts, aweme_id)
            return None
        return await download(self, aweme_item, *args, **kwargs)

    async def batch_get_note_comments(self, aweme_list, *args, **kwargs):
        tracker = _tracker(self)
        filtered = []
        for aweme_id in aweme_list or []:
            text = str(aweme_id or "")
            if allowed_aweme_ids(tracker, text, max_posts):
                filtered.append(aweme_id)
            else:
                logger.info("跳过超出 max_posts=%s 的作品评论: %s", max_posts, text)
        return await batch(self, filtered, *args, **kwargs)

    crawler_cls.download_media = download_media
    crawler_cls.batch_get_note_comments = batch_get_note_comments
    return True, f"已限制媒体和评论最多 {max_posts} 条作品"


def _tracker(instance) -> dict:
    tracker = getattr(instance, "_douyin_aweme_quota", None)
    if tracker is None:
        tracker = {"ids": []}
        instance._douyin_aweme_quota = tracker
    return tracker


def _remember_failure(owner: Any, record: dict) -> None:
    bucket = getattr(owner, "_douyin_comment_failures", None)
    if bucket is None:
        bucket = []
        owner._douyin_comment_failures = bucket
    bucket.append(record)


def _emit_failure(owner: Any, work_id: str, exc: BaseException) -> dict:
    exc_type = type(exc).__name__
    reason = classify_exc_type(exc_type, str(exc))
    record = failure_record(work_id, reason, f"{exc_type}: {exc}")
    line = format_failure_log(work_id or "-", reason, exc_type, str(exc))
    logger.error(line)
    print(line)
    if owner is not None:
        _remember_failure(owner, record)
    return record


def attach_sub_comment_cap(client_cls: type, max_sub_comments: int) -> tuple[bool, str]:
    """给 get_sub_comments 加上每帖楼中楼上限。max_sub_comments<=0 时不再请求楼中楼。"""

    original = getattr(client_cls, "get_sub_comments", None)
    if not callable(original):
        return False, "DouYinClient 缺少 get_sub_comments，无法限制楼中楼数量"

    async def get_sub_comments(self, aweme_id: str, comment_id: str, cursor: int = 0, *args, **kwargs):
        counts = getattr(self, "_douyin_sub_counts", None)
        if counts is None:
            counts = {}
            self._douyin_sub_counts = counts
        key = str(aweme_id or "")
        used = counts.get(key, 0)
        if max_sub_comments <= 0 or used >= max_sub_comments:
            return {"has_more": 0, "cursor": 0, "comments": []}
        try:
            result = await original(self, aweme_id, comment_id, cursor, *args, **kwargs)
        except Exception as exc:
            _emit_failure(self, key, exc)
            return {"has_more": 0, "cursor": cursor or 0, "comments": []}
        if not isinstance(result, dict):
            return result
        comments = list(result.get("comments") or [])
        remain = max_sub_comments - used
        if len(comments) > remain:
            comments = comments[:remain]
            result = dict(result)
            result["comments"] = comments
            result["has_more"] = 0
        else:
            result = dict(result)
            result["comments"] = comments
            if used + len(comments) >= max_sub_comments:
                result["has_more"] = 0
        counts[key] = used + len(comments)
        return result

    client_cls.get_sub_comments = get_sub_comments
    return True, f"已限制每帖楼中楼最多 {max_sub_comments} 条"


def attach_comment_error_guard(crawler_cls: type) -> tuple[bool, str]:
    """捕获 get_comments 里未被上游处理的异常，避免未等待的 asyncio 任务。"""

    original = getattr(crawler_cls, "get_comments", None)
    if not callable(original):
        return False, "DouYinCrawler 缺少 get_comments，无法捕获评论拉取异常"

    async def get_comments(self, aweme_id: str, semaphore, *args, **kwargs):
        try:
            return await original(self, aweme_id, semaphore, *args, **kwargs)
        except Exception as exc:
            _emit_failure(self, str(aweme_id or ""), exc)
            return None

    crawler_cls.get_comments = get_comments
    return True, "已捕获评论/楼中楼拉取异常并写入日志"


def install_mediacrawler_guards(env: dict[str, str]) -> list[str]:
    """导入 MediaCrawler 类并打补丁。失败时只记录说明，不中断启动。"""

    notes: list[str] = []
    try:
        max_posts = int(env_get(env, MC_MAX_NOTES, "0") or "0")
    except ValueError:
        max_posts = 0
    try:
        max_sub = int(env_get(env, MC_MAX_SUB_COMMENTS, "0") or "0")
    except ValueError:
        max_sub = 0

    try:
        from media_platform.douyin.core import DouYinCrawler  # type: ignore
    except Exception as exc:  # pragma: no cover - 取决于本机克隆
        notes.append(f"未能导入 DouYinCrawler，max_posts 拦截未生效: {exc}")
        DouYinCrawler = None  # type: ignore
    if DouYinCrawler is not None:
        ok, message = attach_aweme_quota(DouYinCrawler, max_posts)
        notes.append(message if ok else f"max_posts 拦截失败: {message}")
        ok, message = attach_comment_error_guard(DouYinCrawler)
        notes.append(message if ok else f"评论异常捕获失败: {message}")

    try:
        from media_platform.douyin.client import DouYinClient  # type: ignore
    except Exception as exc:  # pragma: no cover
        notes.append(f"未能导入 DouYinClient，楼中楼上限未生效: {exc}")
        DouYinClient = None  # type: ignore
    if DouYinClient is not None:
        ok, message = attach_sub_comment_cap(DouYinClient, max_sub)
        notes.append(message if ok else f"楼中楼上限失败: {message}")

    for note in notes:
        logger.info(note)
        print(f"[douyin-crawl] {note}")
    return notes
