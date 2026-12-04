"""命令行。试采是默认的小规模入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from douyin_crawl.assemble import assemble_batch
from douyin_crawl.batch import create_batch_dir
from douyin_crawl.doctor import doctor_report, resolve_home
from douyin_crawl.fallback import CommandFallback
from douyin_crawl.limits import (
    COLLECT_DEFAULT_COMMENTS,
    COLLECT_DEFAULT_POSTS,
    COLLECT_DEFAULT_SUB_COMMENTS,
    TRIAL_DEFAULT_COMMENTS,
    TRIAL_DEFAULT_POSTS,
    TRIAL_DEFAULT_SUB_COMMENTS,
    MIN_VIDEO_BYTES_DEFAULT,
    CrawlSpec,
    LimitError,
    enforce_limits,
)
from douyin_crawl.revalidate import revalidate_batch
from douyin_crawl.runner import describe_plan, execute_crawl
from douyin_crawl.secrets import load_dotenv


def main(argv: list[str] | None = None) -> int:
    load_dotenv(Path(".env"))
    parser = argparse.ArgumentParser(
        prog="douyin-crawl",
        description="面向多模态数据集构建的抖音采集编排。默认只做小规模试采，允许带上限的楼中楼。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    trial = sub.add_parser("trial", help="试采：1 个关键词，默认 3 条作品，最多 5 条")
    _add_common(trial, TRIAL_DEFAULT_POSTS, TRIAL_DEFAULT_COMMENTS, TRIAL_DEFAULT_SUB_COMMENTS)
    trial.add_argument("--keyword", required=True, help="一个关键词，不要用逗号写多个")

    collect = sub.add_parser("collect", help="按 JSON 配置采集。示例配置同样是 3 条")
    collect.add_argument("--config", required=True, help="配置文件路径")
    collect.add_argument("--dry-run", action="store_true")

    normalize = sub.add_parser("normalize", help="把已有原始目录整理进新批次，不删除旧批次")
    normalize.add_argument("--raw", required=True)
    normalize.add_argument("--keyword", default="")
    normalize.add_argument("--max-posts", type=int, default=TRIAL_MAX_POSTS_SAFE())
    normalize.add_argument("--max-comments", type=int, default=TRIAL_DEFAULT_COMMENTS)
    normalize.add_argument("--max-sub-comments", type=int, default=TRIAL_DEFAULT_SUB_COMMENTS)
    normalize.add_argument("--out-root", default="data/batches")
    normalize.add_argument("--min-video-bytes", type=int, default=MIN_VIDEO_BYTES_DEFAULT)
    normalize.add_argument(
        "--no-fallback",
        action="store_true",
        help="视频不合格时不调用 F2 / yt-dlp",
    )
    _add_sub_comment_flags(normalize, default=True)

    verify = sub.add_parser("verify-videos", help="对已有批次的视频补做流检测，不重新爬取")
    verify.add_argument("--batch", required=True, help="批次目录，例如 data/batches/20261203T125440Z_kw_3aa6")
    verify.add_argument("--min-video-bytes", type=int, default=MIN_VIDEO_BYTES_DEFAULT)

    doctor = sub.add_parser("doctor", help="检查外部工具，不抓取")
    doctor.add_argument("--mediacrawler-home", default=None)

    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            text, code = doctor_report(resolve_home(args.mediacrawler_home))
            print(text)
            return code
        if args.command == "verify-videos":
            return _verify_videos(args)
        if args.command == "normalize":
            return _normalize(args)
        if args.command == "trial":
            spec = _spec_from_namespace(args, mode="trial")
        else:
            spec = _spec_from_file(Path(args.config))
        spec = enforce_limits(spec)
    except (LimitError, OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(describe_plan(spec))
    if getattr(args, "dry_run", False):
        print("这是 dry-run，没有创建批次，也没有访问抖音。")
        return 0
    return execute_crawl(spec)


def TRIAL_MAX_POSTS_SAFE() -> int:
    from douyin_crawl.limits import TRIAL_MAX_POSTS

    return TRIAL_MAX_POSTS


def _add_sub_comment_flags(parser: argparse.ArgumentParser, default: bool = True) -> None:
    parser.set_defaults(sub_comments=default)
    parser.add_argument(
        "--sub-comments",
        dest="sub_comments",
        action="store_true",
        help="采集楼中楼（默认打开，仍受每帖上限约束）",
    )
    parser.add_argument(
        "--no-sub-comments",
        dest="sub_comments",
        action="store_false",
        help="只采集一级评论，不拉楼中楼",
    )


def _add_common(parser: argparse.ArgumentParser, posts: int, comments: int, sub_comments: int) -> None:
    parser.add_argument("--max-posts", type=int, default=posts)
    parser.add_argument("--max-comments", type=int, default=comments)
    parser.add_argument("--max-sub-comments", type=int, default=sub_comments)
    parser.add_argument("--mediacrawler-home", default=None)
    parser.add_argument("--out-root", default="data/batches")
    parser.add_argument("--min-video-bytes", type=int, default=MIN_VIDEO_BYTES_DEFAULT)
    parser.add_argument("--login", choices=["qrcode", "cookie"], default="qrcode")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不抓取")
    _add_sub_comment_flags(parser, default=True)


def _spec_from_namespace(args, mode: str) -> CrawlSpec:
    return CrawlSpec(
        keyword=args.keyword,
        max_posts=args.max_posts,
        max_comments_per_post=args.max_comments,
        login=args.login,
        headless=args.headless,
        mediacrawler_home=str(resolve_home(args.mediacrawler_home)),
        out_root=args.out_root,
        min_video_bytes=args.min_video_bytes,
        mode=mode,
        sub_comments=bool(getattr(args, "sub_comments", True)),
        max_sub_comments_per_post=int(getattr(args, "max_sub_comments", TRIAL_DEFAULT_SUB_COMMENTS)),
    )


def _spec_from_file(path: Path) -> CrawlSpec:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LimitError("配置文件必须是 JSON 对象")
    keyword = data.get("keyword") or data.get("keywords")
    if isinstance(keyword, list):
        keyword = ",".join(str(item) for item in keyword)
    return CrawlSpec(
        keyword=str(keyword or ""),
        max_posts=int(data.get("max_posts", COLLECT_DEFAULT_POSTS)),
        max_comments_per_post=int(data.get("max_comments_per_post", COLLECT_DEFAULT_COMMENTS)),
        login=str(data.get("login", "qrcode")),
        headless=bool(data.get("headless", False)),
        mediacrawler_home=str(resolve_home(data.get("mediacrawler_home"))),
        out_root=str(data.get("out_root", "data/batches")),
        min_video_bytes=int(data.get("min_video_bytes", MIN_VIDEO_BYTES_DEFAULT)),
        mode="collect",
        sub_comments=bool(data.get("sub_comments", True)),
        max_sub_comments_per_post=int(
            data.get("max_sub_comments_per_post", COLLECT_DEFAULT_SUB_COMMENTS)
        ),
    )


def _normalize(args) -> int:
    raw = Path(args.raw)
    if not raw.exists():
        print(f"原始目录不存在: {raw}", file=sys.stderr)
        return 2
    try:
        spec = enforce_limits(
            CrawlSpec(
                keyword=args.keyword or "normalize",
                max_posts=args.max_posts,
                max_comments_per_post=args.max_comments,
                login="qrcode",
                headless=False,
                mediacrawler_home=".",
                out_root=args.out_root,
                min_video_bytes=args.min_video_bytes,
                mode="trial" if args.max_posts <= 5 else "collect",
                sub_comments=bool(getattr(args, "sub_comments", True)),
                max_sub_comments_per_post=int(getattr(args, "max_sub_comments", TRIAL_DEFAULT_SUB_COMMENTS)),
            )
        )
    except LimitError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    batch = create_batch_dir(Path(args.out_root), spec.keyword)
    report = assemble_batch(
        raw_dir=raw,
        batch_dir=batch,
        keyword=spec.keyword,
        max_posts=spec.max_posts,
        max_comments_per_post=spec.max_comments_per_post,
        max_sub_comments_per_post=spec.max_sub_comments_per_post,
        include_sub_comments=bool(spec.sub_comments and spec.max_sub_comments_per_post > 0),
        min_video_bytes=spec.min_video_bytes,
        fallback=None if args.no_fallback else CommandFallback(),
        copy_raw=True,
    )
    print(f"批次目录: {batch}")
    counts = report["counts"]
    print(
        f"作品 {counts['posts']}，评论 {counts['comments']}"
        f"（一级 {counts.get('comments_level1', counts['comments'])}，"
        f"楼中楼 {counts.get('comments_sub', 0)}），"
        f"已验证视频 {counts['videos_ok']}，失败记录 {counts['failures']}"
    )
    return 0


def _verify_videos(args) -> int:
    batch = Path(args.batch)
    try:
        report = revalidate_batch(batch, min_video_bytes=args.min_video_bytes)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    counts = report.get("counts") or {}
    print(f"已补验批次: {batch}")
    print(
        f"已验证视频 {counts.get('videos_ok', 0)}，"
        f"仅容器 {counts.get('videos_unverified', 0)}，"
        f"失败 {counts.get('videos_failed', 0)}"
    )
    print(f"报告: {batch / 'report.json'}")
    return 0
