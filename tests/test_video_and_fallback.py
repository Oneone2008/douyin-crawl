import shutil
import subprocess
from pathlib import Path

import pytest

from douyin_crawl.fallback import _best_video, page_url_for
from douyin_crawl.video_check import assess_video, detect_container, resolve_ffprobe


WORK = "7123456789012345678"


def test_cover_and_empty_are_not_videos(tmp_path):
    cover = tmp_path / "cover.mp4"
    cover.write_bytes(b"\xff\xd8\xff" + b"\x00" * 80_000)
    assessed = assess_video(cover, min_bytes=1024, prober=lambda path: (True, 1.0, "fake"))
    assert assessed.ok is False
    assert assessed.reason == "image_or_cover"

    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    assert assess_video(empty, min_bytes=32).reason == "empty"

    tiny = tmp_path / "tiny.mp4"
    tiny.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 8)
    assert assess_video(tiny, min_bytes=1024).reason == "too_small"
    assert detect_container(b"\x89PNG\r\n\x1a\n") == "png"


def test_container_only_is_not_ok_or_verified(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 80)
    assessed = assess_video(video, min_bytes=64, prober=lambda path: (None, None, "none"))
    assert assessed.ok is False
    assert assessed.verified is False
    assert assessed.playable is None
    assert assessed.reason == "container_only"
    assert assessed.container == "mp4"


def test_page_url_stays_on_the_same_work():
    assert page_url_for(WORK, None) == f"https://www.douyin.com/video/{WORK}"
    hostile = f"https://evil.example/video/{WORK}"
    assert page_url_for(WORK, hostile) == f"https://www.douyin.com/video/{WORK}"
    ok = f"https://www.douyin.com/video/{WORK}?previous_page=1"
    assert page_url_for(WORK, ok) == ok
    other = "https://www.douyin.com/video/8123456789012345678"
    assert page_url_for(WORK, other) == f"https://www.douyin.com/video/{WORK}"


def test_best_video_ignores_cover(tmp_path):
    (tmp_path / "cover.jpg").write_bytes(b"\xff\xd8\xff" + b"\x11" * 200)
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 40)
    assert _best_video(tmp_path) == video
    only_cover = tmp_path / "only"
    only_cover.mkdir()
    (only_cover / "a.webp").write_bytes(b"RIFFxxxxWEBP")
    assert _best_video(only_cover) is None


def test_ffprobe_accepts_a_real_short_video(tmp_path, monkeypatch):
    binary = resolve_ffprobe()
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        # 若只找到 ffprobe，用它并不能生成测试视频
        pytest.skip("本机没有 ffmpeg")
    if binary is None:
        pytest.skip("本机没有 ffprobe")
    monkeypatch.setenv("FFPROBE_BIN", binary)
    target = tmp_path / "real.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=0.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(target),
        ],
        check=True,
        capture_output=True,
    )
    assessed = assess_video(target, min_bytes=128)
    assert assessed.ok is True
    assert assessed.playable is True
    assert assessed.verified is True
    assert assessed.container == "mp4"
