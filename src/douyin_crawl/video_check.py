"""判断一个文件是不是可用的视频。封面图、空文件和过小文件都不算成功。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VideoAssessment:
    ok: bool
    reason: str
    nbytes: int
    playable: bool | None
    probe_tool: str
    duration_sec: float | None
    container: str
    verified: bool


def _magic(path: Path) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read(32)
    except OSError:
        return b""


def detect_container(header: bytes) -> str:
    if len(header) >= 3 and header[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if header.startswith(b"\x89PNG"):
        return "png"
    if header.startswith(b"GIF8"):
        return "gif"
    if header.startswith(b"RIFF") and b"WEBP" in header[:16]:
        return "webp"
    if header.startswith(b"<!DOCTYPE") or header.startswith(b"<html") or header.startswith(b"<!doctype"):
        return "html"
    stripped = header.lstrip()
    if stripped.startswith(b"{") or stripped.startswith(b"<"):
        return "text"
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return "mp4"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if header.startswith(b"FLV"):
        return "flv"
    return "unknown"


def _windows_name(name: str) -> str:
    return f"{name}.exe" if os.name == "nt" else name


def resolve_ffprobe() -> str | None:
    """定位 ffprobe。环境变量优先，其次 PATH，再尝试常见安装位置。"""

    named = os.environ.get("FFPROBE_BIN", "").strip()
    if named:
        path = Path(named).expanduser()
        if path.is_file():
            return str(path)
        found = shutil.which(named)
        if found:
            return found
        return named

    found = shutil.which("ffprobe")
    if found:
        return found

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        sibling = Path(ffmpeg).with_name(_windows_name("ffprobe"))
        if sibling.is_file():
            return str(sibling)

    home = Path.home()
    candidates = [
        Path(r"D:\ffmpeg\bin\ffprobe.exe"),
        Path(r"D:\ffmpeg\ffprobe.exe"),
        Path(r"C:\ffmpeg\bin\ffprobe.exe"),
        Path(r"C:\Program Files\ffmpeg\bin\ffprobe.exe"),
        home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe",
        Path("/usr/bin/ffprobe"),
        Path("/usr/local/bin/ffprobe"),
    ]
    # winget / gyan 解压后可能是 D:\ffmpeg\ffmpeg-*-essentials_build\bin\ffprobe.exe
    for root in (Path(r"D:\ffmpeg"), Path(r"C:\ffmpeg")):
        if root.is_dir():
            try:
                candidates.extend(root.glob("**/ffprobe.exe"))
            except OSError:
                pass
    for path in candidates:
        try:
            if path.is_file():
                return str(path)
        except OSError:
            continue
    return None


def _ffprobe_bin() -> str | None:
    return resolve_ffprobe()


def probe_playable(path: Path, timeout_sec: int = 20) -> tuple[bool | None, float | None, str]:
    """返回 (是否有可播放视频流, 时长, 工具名)。

    没有 ffprobe 时 playable 为 None，调用方不得把这种情况说成已经解码成功。
    """

    binary = _ffprobe_bin()
    if not binary:
        return None, None, "none"
    try:
        completed = subprocess.run(
            [
                binary,
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, None, "ffprobe"
    if completed.returncode != 0:
        return False, None, "ffprobe"
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return False, None, "ffprobe"
    streams = payload.get("streams") or []
    has_video = any(item.get("codec_type") == "video" for item in streams)
    duration = None
    raw_duration = (payload.get("format") or {}).get("duration")
    if raw_duration not in (None, "N/A", ""):
        try:
            duration = float(raw_duration)
        except (TypeError, ValueError):
            duration = None
    if not has_video:
        return False, duration, "ffprobe"
    if duration is not None and duration <= 0:
        return False, duration, "ffprobe"
    return True, duration, "ffprobe"


def assess_video(
    path: Path | None,
    *,
    min_bytes: int,
    prober=probe_playable,
) -> VideoAssessment:
    """封面、空文件、过小文件、无法解码的文件都返回 ok=False。

    只有 ffprobe（或测试用 prober）确认存在视频流时，ok 和 verified 才为 True。
    仅识别到 MP4/WebM/FLV 容器、但尚未验证视频流时，reason 为 container_only，
    ok=False，不得记成 videos_ok，也不应阻止后续补下或补验。
    """

    if path is None or not path.is_file():
        return VideoAssessment(False, "missing", 0, None, "none", None, "missing", False)
    try:
        size = path.stat().st_size
    except OSError:
        return VideoAssessment(False, "missing", 0, None, "none", None, "missing", False)
    if size <= 0:
        return VideoAssessment(False, "empty", size, False, "stat", None, "empty", False)

    container = detect_container(_magic(path))
    if container in {"jpeg", "png", "gif", "webp"}:
        return VideoAssessment(
            False, "image_or_cover", size, False, "magic", None, container, False
        )
    if container in {"html", "text"}:
        return VideoAssessment(
            False, "bad_container", size, False, "magic", None, container, False
        )
    if size < min_bytes:
        return VideoAssessment(
            False, "too_small", size, False, "stat", None, container, False
        )
    if container not in {"mp4", "webm", "flv"}:
        return VideoAssessment(
            False, "bad_container", size, False, "magic", None, container, False
        )

    playable, duration, tool = prober(path)
    if playable is False:
        return VideoAssessment(False, "unplayable", size, False, tool, duration, container, False)
    if playable is None:
        return VideoAssessment(
            False, "container_only", size, None, tool, duration, container, False
        )
    return VideoAssessment(True, "ok", size, True, tool, duration, container, True)
