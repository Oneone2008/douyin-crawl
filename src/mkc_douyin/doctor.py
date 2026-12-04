"""检查外部工具是否可见。不登录，不抓取。"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from mkc_douyin.limits import (
    TRIAL_DEFAULT_COMMENTS,
    TRIAL_DEFAULT_POSTS,
    TRIAL_DEFAULT_SUB_COMMENTS,
    TRIAL_MAX_POSTS,
)
from mkc_douyin.secrets import cookie_status
from mkc_douyin.video_check import resolve_ffprobe


def resolve_home(explicit: str | None) -> Path:
    import os

    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("MEDIACRAWLER_HOME", "").strip()
    if env:
        return Path(env).expanduser()
    return Path("external/MediaCrawler")


def doctor_report(home: Path) -> tuple[str, int]:
    media_ok = (home / "main.py").is_file()
    version = sys.version_info
    executable = Path(sys.executable)
    python_label = f"{version.major}.{version.minor}.{version.micro} ({executable})"
    warnings: list[str] = []
    errors: list[str] = []
    if version < (3, 11):
        errors.append("需要 Python 3.11 或以上才能运行 MediaCrawler 编排。")
    elif version >= (3, 14):
        warnings.append(
            "当前是 Python 3.14 环境。MediaCrawler 请改用 "
            r"D:\MKC\mkc-douyin\.venv311\Scripts\python.exe（3.11.9）。"
        )
    exe_text = str(executable)
    if ".venv311" not in exe_text:
        warnings.append(
            "当前解释器不是 .venv311。"
            r"请用 D:\MKC\mkc-douyin\.venv311\Scripts\python.exe 运行采集。"
        )

    ffprobe = resolve_ffprobe()
    if ffprobe:
        ffprobe_line = ffprobe
    else:
        ffprobe_line = "未找到（视频只能做容器判断，不能验证视频流，不得记为 videos_ok）。可安装到 D:\\ffmpeg 或设置 FFPROBE_BIN"
        warnings.append("没有找到 ffprobe。")

    if not media_ok:
        errors.append("没有找到 MediaCrawler 的 main.py。")

    lines = [
        "抖音采集编排层自检（不会打开登录，也不会抓取）",
        f"Python: {python_label}",
        f"MediaCrawler: {home}",
        f"  main.py: {'存在' if media_ok else '不存在'}",
        f"  config/base_config.py: {'存在' if (home / 'config' / 'base_config.py').is_file() else '不存在'}",
        f"f2: {shutil.which('f2') or '未找到'}",
        f"yt-dlp: {shutil.which('yt-dlp') or '未找到'}",
        f"ffprobe: {ffprobe_line}",
        f"Cookie: {cookie_status()}",
        (
            f"试采默认: 1 个关键词，{TRIAL_DEFAULT_POSTS} 条作品，"
            f"每条 {TRIAL_DEFAULT_COMMENTS} 条一级评论、最多 {TRIAL_DEFAULT_SUB_COMMENTS} 条楼中楼，"
            f"硬上限 {TRIAL_MAX_POSTS} 条作品"
        ),
        "楼中楼: 默认允许，须保留真实 parent_comment_id，每帖有上限",
        "CDP: 默认关闭，只有 MKC_ENABLE_CDP=1 才启用",
        "禁止: TikHub 等非官方付费聚合接口",
    ]
    if warnings:
        lines.append("警告:")
        lines.extend(f"  - {item}" for item in warnings)
    if errors:
        lines.append("错误:")
        lines.extend(f"  - {item}" for item in errors)
    code = 1 if errors else 0
    return "\n".join(lines), code
