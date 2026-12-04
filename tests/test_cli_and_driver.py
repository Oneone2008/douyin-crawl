import json
import os
import subprocess
import sys
from pathlib import Path

from douyin_crawl.cli import main
from douyin_crawl.drivers.mediacrawler_entry import _apply_one
from douyin_crawl.revalidate import revalidate_batch

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "src" / "douyin_crawl" / "drivers" / "mediacrawler_entry.py"


class DummyConfig:
    PLATFORM = "xhs"
    KEYWORDS = ""
    CRAWLER_TYPE = "search"
    CRAWLER_MAX_NOTES_COUNT = 15
    CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES = 10
    ENABLE_GET_COMMENTS = False
    ENABLE_GET_SUB_COMMENTS = False
    ENABLE_GET_MEIDAS = False
    SAVE_DATA_OPTION = "db"
    SAVE_DATA_PATH = ""
    LOGIN_TYPE = "qrcode"
    COOKIES = ""
    HEADLESS = False
    MAX_CONCURRENCY_NUM = 4
    ENABLE_GET_WORDCLOUD = True
    CRAWLER_MAX_SLEEP_SEC = 0
    ENABLE_CDP_MODE = True
    CDP_CONNECT_EXISTING = True


def test_apply_config_enables_media_and_sub_comments():
    module = DummyConfig()
    secret = "cookie-secret-value"
    _apply_one(
        module,
        {
            "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
            "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
            "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
            "DOUYIN_CRAWL_MC_SAVE_PATH": "/tmp/douyin-crawl-out",
            "DOUYIN_CRAWL_MC_LOGIN": "cookie",
            "DOUYIN_CRAWL_MC_HEADLESS": "0",
            "DY_COOKIES": secret,
        },
    )
    assert module.PLATFORM == "dy"
    assert module.ENABLE_GET_SUB_COMMENTS is True
    assert module.ENABLE_GET_COMMENTS is True
    assert module.ENABLE_GET_MEIDAS is True
    assert module.CRAWLER_MAX_NOTES_COUNT == 3
    assert module.SAVE_DATA_OPTION == "jsonl"
    assert module.COOKIES == secret
    assert module.CRAWLER_MAX_SLEEP_SEC >= 2
    assert module.ENABLE_CDP_MODE is False
    assert module.CDP_CONNECT_EXISTING is False


def test_apply_config_can_disable_sub_comments():
    module = DummyConfig()
    _apply_one(
        module,
        {
            "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
            "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
            "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
            "DOUYIN_CRAWL_MC_SUB_COMMENTS": "0",
            "DOUYIN_CRAWL_MC_SAVE_PATH": "/tmp/douyin-crawl-out",
            "DOUYIN_CRAWL_MC_LOGIN": "qrcode",
            "DOUYIN_CRAWL_MC_HEADLESS": "0",
        },
    )
    assert module.ENABLE_GET_SUB_COMMENTS is False


def test_driver_dry_run_hides_cookie(tmp_path):
    home = tmp_path / "MediaCrawler"
    home.mkdir()
    (home / "config.py").write_text(
        "\n".join(
            [
                "PLATFORM='xhs'",
                "KEYWORDS=''",
                "CRAWLER_TYPE='search'",
                "CRAWLER_MAX_NOTES_COUNT=15",
                "CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES=10",
                "ENABLE_GET_COMMENTS=False",
                "ENABLE_GET_SUB_COMMENTS=False",
                "ENABLE_GET_MEDIA=False",
                "ENABLE_GET_MEIDAS=False",
                "SAVE_DATA_OPTION='db'",
                "SAVE_DATA_PATH=''",
                "LOGIN_TYPE='qrcode'",
                "COOKIES=''",
                "HEADLESS=False",
                "MAX_CONCURRENCY_NUM=4",
                "ENABLE_GET_WORDCLOUD=True",
                "ENABLE_IP_PROXY=True",
                "START_PAGE=3",
                "CRAWLER_MAX_SLEEP_SEC=0",
            ]
        ),
        encoding="utf-8",
    )
    secret = "super-secret-cookie-token"
    env = os.environ.copy()
    env.update(
        {
            "DOUYIN_CRAWL_MC_HOME": str(home),
            "DOUYIN_CRAWL_MC_DRY": "1",
            "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
            "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
            "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
            "DOUYIN_CRAWL_MC_SAVE_PATH": str(tmp_path / "out"),
            "DOUYIN_CRAWL_MC_LOGIN": "cookie",
            "DOUYIN_CRAWL_MC_HEADLESS": "0",
            "DY_COOKIES": secret,
        }
    )
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(
        [sys.executable, str(ENTRY)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    assert completed.returncode == 0, completed.stderr
    assert "sub_comments=true" in completed.stdout
    assert "get_media=True" in completed.stdout
    assert "cookies=已设置" in completed.stdout
    assert secret not in completed.stdout
    assert secret not in completed.stderr


def test_driver_runs_fake_crawler_without_reparsing(tmp_path):
    home = tmp_path / "MediaCrawler"
    home.mkdir()
    (home / "config.py").write_text(
        "PLATFORM='xhs'\nKEYWORDS=''\nCRAWLER_TYPE='search'\n"
        "CRAWLER_MAX_NOTES_COUNT=15\nCRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES=10\n"
        "ENABLE_GET_COMMENTS=False\nENABLE_GET_SUB_COMMENTS=False\n"
        "ENABLE_GET_MEDIA=False\nENABLE_GET_MEIDAS=False\nSAVE_DATA_OPTION='db'\n"
        "SAVE_DATA_PATH=''\nLOGIN_TYPE='qrcode'\nCOOKIES=''\nHEADLESS=False\n"
        "MAX_CONCURRENCY_NUM=4\nENABLE_GET_WORDCLOUD=True\nENABLE_IP_PROXY=False\n"
        "START_PAGE=1\nCRAWLER_MAX_SLEEP_SEC=2\n",
        encoding="utf-8",
    )
    (home / "cmd_arg.py").write_text(
        "async def parse_cmd(argv=None):\n    raise SystemExit('不应再解析命令行')\n",
        encoding="utf-8",
    )
    (home / "main.py").write_text(
        "\n".join(
            [
                "import asyncio",
                "from pathlib import Path",
                "import config",
                "import cmd_arg",
                "def main():",
                "    result = cmd_arg.parse_cmd()",
                "    if asyncio.iscoroutine(result):",
                "        result = asyncio.run(result)",
                "    assert result.init_db is None",
                "    path = Path(config.SAVE_DATA_PATH) / 'seen.txt'",
                "    path.parent.mkdir(parents=True, exist_ok=True)",
                "    path.write_text('|'.join([",
                "        config.PLATFORM,",
                "        str(config.ENABLE_GET_SUB_COMMENTS),",
                "        str(config.ENABLE_GET_MEDIA),",
                "        str(config.CRAWLER_MAX_NOTES_COUNT),",
                "        str(bool(config.COOKIES)),",
                "    ]), encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )
    save = tmp_path / "save"
    secret = "another-secret-cookie"
    env = os.environ.copy()
    env.update(
        {
            "DOUYIN_CRAWL_MC_HOME": str(home),
            "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
            "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
            "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
            "DOUYIN_CRAWL_MC_SAVE_PATH": str(save),
            "DOUYIN_CRAWL_MC_LOGIN": "cookie",
            "DOUYIN_CRAWL_MC_HEADLESS": "0",
            "DY_COOKIES": secret,
        }
    )
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(
        [sys.executable, str(ENTRY)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    assert completed.returncode == 0, completed.stderr
    seen = (save / "seen.txt").read_text(encoding="utf-8")
    assert seen == "dy|True|True|3|True"
    assert secret not in seen


def test_cli_dry_run_and_limits(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DY_COOKIES", "cli-secret-cookie")
    code = main(["trial", "--keyword", "人工智能", "--dry-run", "--out-root", str(tmp_path / "batches")])
    assert code == 0
    assert not (tmp_path / "batches").exists()
    out = capsys.readouterr().out
    assert "楼中楼: 打开" in out
    assert main(["trial", "--keyword", "人工智能", "--max-posts", "6"]) == 2
    assert main(["trial", "--keyword", "人工智能,数学", "--dry-run"]) == 2
    assert main(["doctor"]) == 1
    captured = capsys.readouterr()
    assert "cli-secret-cookie" not in captured.out
    assert "cli-secret-cookie" not in captured.err
    assert "没有创建批次" in out
    assert "Python:" in captured.out
    assert "ffprobe:" in captured.out
    assert "DOUYIN_CRAWL_ENABLE_CDP=1" in captured.out


def test_cli_normalize(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "posts.jsonl").write_text(
        json.dumps(
            {
                "aweme_id": "7555555555555555555",
                "desc": "只整理，不下载",
                "create_time": 1760000000,
                "aweme_url": "https://www.douyin.com/video/7555555555555555555",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "batches"
    code = main(
        [
            "normalize",
            "--raw",
            str(raw),
            "--keyword",
            "人工智能",
            "--max-posts",
            "3",
            "--no-fallback",
            "--out-root",
            str(out),
            "--min-video-bytes",
            "64",
        ]
    )
    assert code == 0
    batches = [path for path in out.iterdir() if path.is_dir()]
    assert len(batches) == 1
    report = json.loads((batches[0] / "report.json").read_text(encoding="utf-8"))
    assert report["counts"]["posts"] == 1
    assert report["counts"]["videos_ok"] == 0
    posts = (batches[0] / "posts.jsonl").read_text(encoding="utf-8")
    assert "只整理，不下载" in posts
    assert '"path": null' in posts


def test_verify_videos_updates_report(tmp_path):
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "videos").mkdir()
    video = batch / "videos" / "7555555555555555555.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 80)
    (batch / "posts.jsonl").write_text(
        json.dumps(
            {
                "work_id": "7555555555555555555",
                "comment_ids": ["c1"],
                "video": {
                    "status": "container_only",
                    "path": "videos/7555555555555555555.mp4",
                    "source": "mediacrawler",
                    "bytes": video.stat().st_size,
                    "reason": "container_only",
                    "playable": None,
                    "duration_sec": None,
                    "probe_tool": "none",
                    "verified": False,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (batch / "report.json").write_text(
        json.dumps({"counts": {"posts": 1, "comments": 1, "videos_ok": 0, "videos_unverified": 1, "videos_failed": 0}}),
        encoding="utf-8",
    )
    report = revalidate_batch(batch, min_video_bytes=64, prober=lambda path: (True, 2.5, "fake"))
    assert report["counts"]["videos_ok"] == 1
    assert report["counts"]["videos_unverified"] == 0
    assert report["counts"]["comments"] == 1
    post = json.loads((batch / "posts.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert post["video"]["status"] == "ok"
    assert post["video"]["verified"] is True
    assert post["video"]["playable"] is True


def test_cdp_follows_public_name_and_legacy_fallback():
    from douyin_crawl.envnames import ENABLE_CDP, legacy_name

    enabled = DummyConfig()
    _apply_one(enabled, _sample_mc_env() | {ENABLE_CDP: "1"})
    assert enabled.ENABLE_CDP_MODE is True
    assert enabled.CDP_CONNECT_EXISTING is True

    legacy = DummyConfig()
    old = legacy_name(ENABLE_CDP)
    assert old == "".join(chr(code) for code in (77, 75, 67)) + "_ENABLE_CDP"
    _apply_one(legacy, _sample_mc_env() | {old: "1"})
    assert legacy.ENABLE_CDP_MODE is True

    preferred = DummyConfig()
    _apply_one(preferred, _sample_mc_env() | {ENABLE_CDP: "0", old: "1"})
    assert preferred.ENABLE_CDP_MODE is False


def _sample_mc_env() -> dict[str, str]:
    return {
        "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
        "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
        "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
        "DOUYIN_CRAWL_MC_SAVE_PATH": "/tmp/douyin-crawl-out",
        "DOUYIN_CRAWL_MC_LOGIN": "qrcode",
        "DOUYIN_CRAWL_MC_HEADLESS": "0",
    }


def _legacy_only(env: dict[str, str]) -> dict[str, str]:
    from douyin_crawl.envnames import legacy_name

    return {legacy_name(key) if key.startswith("DOUYIN_CRAWL_") else key: value for key, value in env.items()}


def test_apply_config_accepts_legacy_media_env_names():
    module = DummyConfig()
    _apply_one(module, _legacy_only(_sample_mc_env()))
    assert module.KEYWORDS == "人工智能"
    assert module.CRAWLER_MAX_NOTES_COUNT == 3
    assert module.ENABLE_CDP_MODE is False


def test_driver_dry_run_accepts_legacy_env_names(tmp_path):
    home = tmp_path / "MediaCrawler"
    home.mkdir()
    (home / "config.py").write_text(
        "\n".join(
            [
                "PLATFORM='xhs'",
                "KEYWORDS=''",
                "CRAWLER_TYPE='search'",
                "CRAWLER_MAX_NOTES_COUNT=15",
                "CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES=10",
                "ENABLE_GET_COMMENTS=False",
                "ENABLE_GET_SUB_COMMENTS=False",
                "ENABLE_GET_MEDIA=False",
                "ENABLE_GET_MEIDAS=False",
                "SAVE_DATA_OPTION='db'",
                "SAVE_DATA_PATH=''",
                "LOGIN_TYPE='qrcode'",
                "COOKIES=''",
                "HEADLESS=False",
                "MAX_CONCURRENCY_NUM=4",
                "ENABLE_GET_WORDCLOUD=True",
                "ENABLE_IP_PROXY=True",
                "START_PAGE=3",
                "CRAWLER_MAX_SLEEP_SEC=0",
                "ENABLE_CDP_MODE=True",
                "CDP_CONNECT_EXISTING=True",
            ]
        ),
        encoding="utf-8",
    )
    fresh = {
        "DOUYIN_CRAWL_MC_HOME": str(home),
        "DOUYIN_CRAWL_MC_DRY": "1",
        "DOUYIN_CRAWL_MC_KEYWORDS": "人工智能",
        "DOUYIN_CRAWL_MC_MAX_NOTES": "3",
        "DOUYIN_CRAWL_MC_MAX_COMMENTS": "10",
        "DOUYIN_CRAWL_MC_SAVE_PATH": str(tmp_path / "out"),
        "DOUYIN_CRAWL_MC_LOGIN": "cookie",
        "DOUYIN_CRAWL_MC_HEADLESS": "0",
        "DY_COOKIES": "legacy-cookie-token",
    }
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("DOUYIN_CRAWL_"):
            env.pop(key, None)
    env.update(_legacy_only(fresh))
    env.setdefault("PYTHONIOENCODING", "utf-8")
    completed = subprocess.run(
        [sys.executable, str(ENTRY)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    assert completed.returncode == 0, completed.stderr
    assert "keywords=人工智能" in completed.stdout
    assert "max_notes=3" in completed.stdout
    assert "legacy-cookie-token" not in completed.stdout
    assert "legacy-cookie-token" not in completed.stderr


def test_tracked_files_omit_legacy_codename():
    """跟踪文件里不应再出现历史代号。用码点拼出，避免本测试自己留下那三个字母。"""

    needle = "".join(chr(code) for code in (109, 107, 99))
    completed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    hits = []
    for name in completed.stdout.decode("utf-8").split("\0"):
        if not name:
            continue
        path = ROOT / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        if needle in text:
            hits.append(name)
    assert hits == []


def test_repo_does_not_vendor_crawlers_or_secrets():
    text_names = {".py", ".md", ".json", ".toml", ".sh", ".example", ".txt"}
    skip_dirs = {".git", ".venv", ".venv311", "__pycache__", ".pytest_cache", ".pytest-tmp", "external", "data"}
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in skip_dirs for part in path.parts):
            continue
        assert path.name != "core.py" or "media_platform" not in path.parts
        if path.suffix not in text_names and path.name not in {".gitignore", ".env.example"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        # 域名拆开写，避免检查脚本自己的源码被误伤。
        for banned in ("tik" + "hub.io", "api." + "tikhub"):
            assert banned not in text
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for needle in ("external/", ".env", "cookie", "data/batches/**", "*_user_data_dir/"):
        assert needle in gitignore
    # 本机可以有 gitignore 掉的 MediaCrawler 克隆，但不能把它当成仓库正文提交。
