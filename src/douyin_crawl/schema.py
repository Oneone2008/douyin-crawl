"""规范化输出的字段。原始 MediaCrawler 文件另存，不在这里裁掉历史。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = 1
CN_TZ = timezone(timedelta(hours=8))

POST_KEYS = (
    "schema_version",
    "work_id",
    "aweme_id",
    "item_id",
    "text",
    "published_at",
    "collected_at",
    "aweme_url",
    "aweme_type",
    "nickname",
    "liked_count",
    "collected_count",
    "comment_count",
    "share_count",
    "cover_url",
    "video_download_url",
    "source_keyword",
    "video",
    "comment_ids",
)

COMMENT_KEYS = (
    "schema_version",
    "work_id",
    "aweme_id",
    "comment_id",
    "text",
    "published_at",
    "parent_comment_id",
    "level",
    "like_count",
    "sub_comment_count",
    "nickname",
)

VIDEO_KEYS = (
    "status",
    "path",
    "source",
    "bytes",
    "reason",
    "playable",
    "duration_sec",
    "probe_tool",
    "verified",
)


def now_cn() -> str:
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def to_cn_iso(value) -> str | None:
    """把秒或毫秒时间戳转成东八区时间。已经是字符串的原样保留。"""

    if value is None or value == "":
        return None
    if isinstance(value, str) and not value.strip().isdigit():
        return value.strip()
    try:
        number = int(str(value).strip())
    except ValueError:
        return str(value)
    if number > 10_000_000_000:
        number //= 1000
    return datetime.fromtimestamp(number, CN_TZ).isoformat(timespec="seconds")


def as_text(value) -> str | None:
    if value is None:
        return None
    return str(value)
