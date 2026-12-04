"""试采与正式采集的规模上限。

默认必须很小。试采命令写死为 1 个关键词、最多 5 条作品，
不读取“确认大规模”的环境变量。允许采集楼中楼，但每帖有上限。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from douyin_crawl.envnames import CONFIRM_LARGE_CRAWL, env_get


TRIAL_DEFAULT_POSTS = 3
TRIAL_MAX_POSTS = 5
TRIAL_DEFAULT_COMMENTS = 10
TRIAL_MAX_COMMENTS = 30
TRIAL_DEFAULT_SUB_COMMENTS = 20
TRIAL_MAX_SUB_COMMENTS = 50

COLLECT_DEFAULT_POSTS = 3
COLLECT_DEFAULT_COMMENTS = 10
COLLECT_DEFAULT_SUB_COMMENTS = 20
# 未显式确认时，正式采集也不超过试采量级，避免把示例配置改大后误跑。
COLLECT_MAX_POSTS_WITHOUT_CONFIRM = 5
COLLECT_MAX_COMMENTS_WITHOUT_CONFIRM = 30
COLLECT_MAX_SUB_COMMENTS_WITHOUT_CONFIRM = 50
# 确认后仍然设上限，避免一次任务扫完整站。
COLLECT_MAX_POSTS_CONFIRMED = 30
COLLECT_MAX_COMMENTS_CONFIRMED = 100
COLLECT_MAX_SUB_COMMENTS_CONFIRMED = 100
COLLECT_MAX_KEYWORDS_CONFIRMED = 3

MIN_VIDEO_BYTES_DEFAULT = 32 * 1024


class LimitError(ValueError):
    """规模、关键词或评论层级不符合本仓库的采集约束。"""


@dataclass(frozen=True)
class CrawlSpec:
    """一次采集的规模与登录方式。不含 Cookie 明文。"""

    keyword: str
    max_posts: int
    max_comments_per_post: int
    login: str
    headless: bool
    mediacrawler_home: str
    out_root: str
    min_video_bytes: int = MIN_VIDEO_BYTES_DEFAULT
    mode: str = "trial"
    sub_comments: bool = True
    max_sub_comments_per_post: int = TRIAL_DEFAULT_SUB_COMMENTS


def _split_keywords(keyword: str) -> list[str]:
    text = keyword.replace("，", ",").strip()
    return [part.strip() for part in text.split(",") if part.strip()]


def confirm_large_crawl() -> bool:
    raw = env_get(os.environ, CONFIRM_LARGE_CRAWL, "") or ""
    return raw.strip().lower() in {
        "1",
        "yes",
        "true",
        "y",
    }


def enforce_limits(spec: CrawlSpec) -> CrawlSpec:
    """返回校验后的规格。允许楼中楼，但必须守住每帖上限。"""

    if spec.login not in {"qrcode", "cookie"}:
        raise LimitError("login 只能是 qrcode 或 cookie。")
    if spec.max_posts < 1:
        raise LimitError("max_posts 至少为 1。")
    if spec.max_comments_per_post < 0:
        raise LimitError("max_comments_per_post 不能为负数。")
    if spec.max_sub_comments_per_post < 0:
        raise LimitError("max_sub_comments_per_post 不能为负数。")
    if spec.sub_comments is False and spec.max_sub_comments_per_post > 0:
        # 允许显式关闭楼中楼；关闭时把上限视为 0，避免配置互相矛盾。
        spec = CrawlSpec(
            **{**spec.__dict__, "max_sub_comments_per_post": 0}
        )
    if spec.min_video_bytes < 1:
        raise LimitError("min_video_bytes 至少为 1。")

    keywords = _split_keywords(spec.keyword)
    if not keywords:
        raise LimitError("关键词不能为空。")

    if spec.mode == "trial":
        if len(keywords) != 1:
            raise LimitError("试采只能有 1 个关键词，不要用逗号分隔多个词。")
        if spec.max_posts > TRIAL_MAX_POSTS:
            raise LimitError(
                f"试采最多 {TRIAL_MAX_POSTS} 条作品，当前是 {spec.max_posts}。"
                "这是硬上限，不会因为环境变量放宽。"
            )
        if spec.max_comments_per_post > TRIAL_MAX_COMMENTS:
            raise LimitError(
                f"试采每条作品最多 {TRIAL_MAX_COMMENTS} 条一级评论，"
                f"当前是 {spec.max_comments_per_post}。"
            )
        if spec.max_sub_comments_per_post > TRIAL_MAX_SUB_COMMENTS:
            raise LimitError(
                f"试采每条作品最多 {TRIAL_MAX_SUB_COMMENTS} 条楼中楼，"
                f"当前是 {spec.max_sub_comments_per_post}。"
            )
        return spec

    if spec.mode != "collect":
        raise LimitError(f"未知采集模式: {spec.mode}")

    confirmed = confirm_large_crawl()
    post_cap = (
        COLLECT_MAX_POSTS_CONFIRMED
        if confirmed
        else COLLECT_MAX_POSTS_WITHOUT_CONFIRM
    )
    comment_cap = (
        COLLECT_MAX_COMMENTS_CONFIRMED
        if confirmed
        else COLLECT_MAX_COMMENTS_WITHOUT_CONFIRM
    )
    sub_cap = (
        COLLECT_MAX_SUB_COMMENTS_CONFIRMED
        if confirmed
        else COLLECT_MAX_SUB_COMMENTS_WITHOUT_CONFIRM
    )
    keyword_cap = COLLECT_MAX_KEYWORDS_CONFIRMED if confirmed else 1
    if len(keywords) > keyword_cap:
        raise LimitError(
            f"当前允许 {keyword_cap} 个关键词，实际有 {len(keywords)} 个。"
            + f"未设置 {CONFIRM_LARGE_CRAWL}=yes 时只能 1 个关键词。"
        )
    if spec.max_posts > post_cap:
        raise LimitError(
            f"当前允许最多 {post_cap} 条作品，实际为 {spec.max_posts}。"
            + f"更大的数量需要先设置 {CONFIRM_LARGE_CRAWL}=yes，"
            + f"确认后上限仍为 {COLLECT_MAX_POSTS_CONFIRMED}。"
        )
    if spec.max_comments_per_post > comment_cap:
        raise LimitError(
            f"当前每条作品最多 {comment_cap} 条一级评论，"
            f"实际为 {spec.max_comments_per_post}。"
        )
    if spec.max_sub_comments_per_post > sub_cap:
        raise LimitError(
            f"当前每条作品最多 {sub_cap} 条楼中楼，"
            f"实际为 {spec.max_sub_comments_per_post}。"
        )
    return spec
