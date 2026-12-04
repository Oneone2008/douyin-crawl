"""启动外部 MediaCrawler，再把产物整理进新批次。"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from douyin_crawl.assemble import assemble_batch
from douyin_crawl.crawl_failures import apply_crawl_log_failures
from douyin_crawl.batch import create_batch_dir, write_json
from douyin_crawl.envnames import (
    MC_HEADLESS,
    MC_HOME,
    MC_KEYWORDS,
    MC_LOGIN,
    MC_MAX_COMMENTS,
    MC_MAX_NOTES,
    MC_MAX_SUB_COMMENTS,
    MC_SAVE_PATH,
    MC_SUB_COMMENTS,
)
from douyin_crawl.fallback import CommandFallback
from douyin_crawl.limits import CrawlSpec
from douyin_crawl.schema import now_cn
from douyin_crawl.secrets import cookie_status, read_cookie, redact

ENTRY = Path(__file__).resolve().parent / "drivers" / "mediacrawler_entry.py"
HEARTBEAT_SEC = 30


def describe_plan(spec: CrawlSpec) -> str:
    home = Path(spec.mediacrawler_home)
    ready = "已找到 main.py" if (home / "main.py").is_file() else "未找到 main.py"
    if spec.sub_comments and spec.max_sub_comments_per_post > 0:
        sub_line = f"  楼中楼: 打开，每帖最多 {spec.max_sub_comments_per_post} 条（保留真实父评论 id）"
    else:
        sub_line = "  楼中楼: 关闭"
    return "\n".join(
        [
            "计划调用外部 MediaCrawler（不修改它的源码，不把 Cookie 写进命令行）",
            f"  模式: {spec.mode}",
            f"  目录: {home}（{ready}）",
            f"  关键词: {spec.keyword}",
            f"  作品上限: {spec.max_posts}（搜索页可能多返回结果，只对前 {spec.max_posts} 条下载媒体和评论）",
            f"  每条一级评论上限: {spec.max_comments_per_post}",
            sub_line,
            "  媒体下载: 打开",
            f"  登录: {spec.login}",
            f"  Cookie: {cookie_status()}",
            f"  输出根目录: {spec.out_root}",
            "  新数据写入新批次，不删除已有批次。",
            "  MediaCrawler 日志会实时写入 logs/mediacrawler.log。",
        ]
    )


def execute_crawl(spec: CrawlSpec) -> int:
    home = Path(spec.mediacrawler_home).expanduser().resolve()
    if not (home / "main.py").is_file():
        print(describe_plan(spec), file=sys.stderr)
        print(
            "找不到 MediaCrawler。请先运行 scripts/bootstrap_mediacrawler.sh，"
            "或设置 MEDIACRAWLER_HOME。",
            file=sys.stderr,
        )
        return 2

    batch = create_batch_dir(Path(spec.out_root), spec.keyword)
    started = now_cn()
    write_json(
        batch / "manifest.json",
        {
            "status": "running",
            "started_at": started,
            "keyword": spec.keyword,
            "mode": spec.mode,
            "max_posts": spec.max_posts,
            "max_comments_per_post": spec.max_comments_per_post,
            "max_sub_comments_per_post": spec.max_sub_comments_per_post,
            "sub_comments": bool(spec.sub_comments and spec.max_sub_comments_per_post > 0),
            "mediacrawler_home": str(home),
        },
    )
    save_path = (batch / "raw" / "mediacrawler").resolve()
    save_path.mkdir(parents=True, exist_ok=True)
    before = _snapshot(home / "data")
    code, log_note = _launch(spec, home, save_path, batch / "logs" / "mediacrawler.log")
    _copy_new_legacy_files(home / "data", before, save_path / "legacy")

    report = assemble_batch(
        raw_dir=save_path,
        batch_dir=batch,
        keyword=spec.keyword,
        max_posts=spec.max_posts,
        max_comments_per_post=spec.max_comments_per_post,
        max_sub_comments_per_post=spec.max_sub_comments_per_post,
        include_sub_comments=bool(spec.sub_comments and spec.max_sub_comments_per_post > 0),
        min_video_bytes=spec.min_video_bytes,
        collected_at=started,
        fallback=CommandFallback(),
        copy_raw=False,
    )
    report["mode"] = spec.mode
    report["crawl_exit_code"] = code
    report["crawl_log"] = log_note
    report["mediacrawler_home"] = str(home)
    added = apply_crawl_log_failures(batch, batch / "logs" / "mediacrawler.log", report)
    if added:
        print(f"已从日志补记 {len(added)} 条评论/楼中楼拉取失败。")
    write_json(batch / "report.json", report)
    write_json(
        batch / "manifest.json",
        {
            "status": "finished" if code == 0 else "failed",
            "started_at": started,
            "finished_at": now_cn(),
            "keyword": spec.keyword,
            "mode": spec.mode,
            "crawl_exit_code": code,
            "batch_dir": str(batch),
        },
    )
    print(f"批次目录: {batch}")
    print(f"失败与计数: {batch / 'report.json'}")
    if code != 0:
        print(f"MediaCrawler 退出码 {code}。原始输出和失败记录都留在该批次里。", file=sys.stderr)
    return code


def _launch(spec: CrawlSpec, home: Path, save_path: Path, log_path: Path) -> tuple[int, str]:
    cookie = read_cookie() if spec.login == "cookie" else ""
    env = os.environ.copy()
    env[MC_HOME] = str(home)
    env[MC_KEYWORDS] = spec.keyword
    env[MC_MAX_NOTES] = str(spec.max_posts)
    env[MC_MAX_COMMENTS] = str(spec.max_comments_per_post)
    env[MC_MAX_SUB_COMMENTS] = str(spec.max_sub_comments_per_post if spec.sub_comments else 0)
    env[MC_SUB_COMMENTS] = "1" if spec.sub_comments and spec.max_sub_comments_per_post > 0 else "0"
    env[MC_SAVE_PATH] = str(save_path)
    env[MC_LOGIN] = spec.login
    env[MC_HEADLESS] = "1" if spec.headless else "0"
    env["PYTHONPATH"] = str(home) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    if cookie:
        env["DY_COOKIES"] = cookie
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", str(ENTRY)],
            cwd=home,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
    except OSError as exc:
        log_path.write_text(str(exc), encoding="utf-8")
        return 127, "无法启动解释器"

    lines: queue.Queue[bytes | None] = queue.Queue()

    def _reader() -> None:
        try:
            assert proc.stdout is not None
            while True:
                chunk = proc.stdout.readline()
                if not chunk:
                    break
                lines.put(chunk)
        finally:
            lines.put(None)

    threading.Thread(target=_reader, daemon=True).start()
    started = time.time()
    last_output = started
    with log_path.open("w", encoding="utf-8") as log_file:
        while True:
            try:
                item = lines.get(timeout=1)
            except queue.Empty:
                if time.time() - last_output >= HEARTBEAT_SEC:
                    elapsed = int(time.time() - started)
                    pulse = f"[heartbeat] MediaCrawler 仍在运行，已 {elapsed} 秒\n"
                    log_file.write(pulse)
                    log_file.flush()
                    sys.stdout.write(pulse)
                    sys.stdout.flush()
                    last_output = time.time()
                if proc.poll() is not None and lines.empty():
                    break
                continue
            if item is None:
                break
            text = item.decode("utf-8", errors="replace") if isinstance(item, bytes) else item
            text = redact(text, [cookie])
            log_file.write(text)
            log_file.flush()
            sys.stdout.write(text)
            sys.stdout.flush()
            last_output = time.time()
    return proc.wait(), "logs/mediacrawler.log"


def _snapshot(root: Path) -> set[Path]:
    if not root.exists():
        return set()
    return {path.resolve() for path in root.rglob("*") if path.is_file()}


def _copy_new_legacy_files(root: Path, before: set[Path], dest_root: Path) -> None:
    """旧版如果仍写到自己的 data 目录，只复制本次新增文件，不删除原文件。"""

    if not root.exists():
        return
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved in before:
            continue
        if "cookie" in path.name.lower():
            continue
        relative = path.relative_to(root)
        target = dest_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
