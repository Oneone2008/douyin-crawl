"""视频不合格时，按作品页地址回退到 F2，仍失败再试 yt-dlp。

只接受同一 work_id 的抖音作品页。不把封面图当作下载成功。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from douyin_crawl.secrets import redact
from douyin_crawl.video_check import detect_container

ALLOWED_HOSTS = {
    "www.douyin.com",
    "douyin.com",
    "v.douyin.com",
    "www.iesdouyin.com",
    "iesdouyin.com",
}


@dataclass(frozen=True)
class FallbackResult:
    tool: str
    path: Path | None
    detail: str
    attempts: list[dict]


def page_url_for(work_id: str, raw_url: str | None) -> str:
    """只保留带同一作品 id 的抖音链接，其余一律改回标准作品页。"""

    default = f"https://www.douyin.com/video/{work_id}"
    if not raw_url:
        return default
    parsed = urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HOSTS:
        return default
    blob = f"{parsed.path}?{parsed.query}"
    if work_id not in blob:
        return default
    return raw_url.strip()


class CommandFallback:
    """依次调用本机的 f2 和 yt-dlp。测试可以换成假的下载器。"""

    def __init__(self, timeout_sec: int = 180):
        self.timeout_sec = timeout_sec

    def download(self, *, work_id: str, page_url: str, dest_dir: Path) -> FallbackResult:
        dest_dir.mkdir(parents=True, exist_ok=True)
        attempts: list[dict] = []
        f2_bin = os.environ.get("F2_BIN", "").strip() or shutil.which("f2")
        if not f2_bin:
            attempts.append({"tool": "f2", "ok": False, "detail": "未安装 f2"})
        else:
            for command in _f2_commands(f2_bin, page_url, dest_dir):
                detail = _run(command, dest_dir, self.timeout_sec)
                produced = _best_video(dest_dir)
                attempts.append(
                    {
                        "tool": "f2",
                        "ok": produced is not None and detail[0] == 0,
                        "detail": detail[1],
                    }
                )
                if detail[0] == 0 and produced is not None:
                    return FallbackResult("f2", produced, detail[1], attempts)
        ytdlp = os.environ.get("YT_DLP_BIN", "").strip() or shutil.which("yt-dlp")
        if not ytdlp:
            attempts.append({"tool": "yt-dlp", "ok": False, "detail": "未安装 yt-dlp"})
            return FallbackResult("none", None, "f2 与 yt-dlp 都没有得到视频文件", attempts)
        command = _ytdlp_command(ytdlp, page_url, dest_dir, work_id)
        code, detail = _run(command, dest_dir, self.timeout_sec)
        produced = _best_video(dest_dir)
        attempts.append({"tool": "yt-dlp", "ok": code == 0 and produced is not None, "detail": detail})
        if code == 0 and produced is not None:
            return FallbackResult("yt-dlp", produced, detail, attempts)
        return FallbackResult("yt-dlp", None, detail or "yt-dlp 没有得到视频文件", attempts)


def _f2_commands(binary: str, page_url: str, dest_dir: Path) -> list[list[str]]:
    # 两种常见入口都试。封面、文案、原声不作为成功条件，后面仍会按文件头剔除图片。
    naming = "{aweme_id}"
    return [
        [
            binary,
            "dy",
            "one",
            "--url",
            page_url,
            "--path",
            str(dest_dir),
            "--naming",
            naming,
            "--max-counts",
            "1",
        ],
        [
            binary,
            "douyin",
            "--url",
            page_url,
            "--mode",
            "one",
            "--path",
            str(dest_dir),
            "--naming",
            naming,
            "--max-counts",
            "1",
        ],
    ]


def _ytdlp_command(binary: str, page_url: str, dest_dir: Path, work_id: str) -> list[str]:
    command = [
        binary,
        "--no-playlist",
        "--no-write-thumbnail",
        "--no-write-info-json",
        "-o",
        str(dest_dir / f"{work_id}.%(ext)s"),
        page_url,
    ]
    cookie_file = os.environ.get("DY_COOKIE_FILE", "").strip()
    if cookie_file and Path(cookie_file).is_file():
        command[1:1] = ["--cookies", cookie_file]
    return command


def _run(command: list[str], cwd: Path, timeout_sec: int) -> tuple[int, str]:
    from douyin_crawl.secrets import read_cookie

    secret = read_cookie()
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return 124, f"超时（{timeout_sec} 秒）"
    except OSError as exc:
        return 127, str(exc)
    merged = (completed.stdout or "") + "\n" + (completed.stderr or "")
    tail = redact(merged, [secret]).strip()[-500:]
    return completed.returncode, tail


def _best_video(dest_dir: Path) -> Path | None:
    """只在视频容器里挑选。封面图即使更新、更大，也不算下载成功。"""

    videos: list[Path] = []
    for path in dest_dir.rglob("*"):
        if not path.is_file():
            continue
        try:
            header = path.read_bytes()[:32]
        except OSError:
            continue
        if detect_container(header) in {"mp4", "webm", "flv"}:
            videos.append(path)
    if not videos:
        return None
    return max(videos, key=lambda path: path.stat().st_size)
