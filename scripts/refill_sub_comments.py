#!/usr/bin/env python3
"""单独补抓某个已入库作品的楼中楼。

不重跑整批搜索，不下载视频，不改写 posts.jsonl 和已有视频。
需要登录时会打开可见浏览器；请扫码，不要关闭窗口。
楼中楼拉取失败最多认真重试 2 次（合计最多 3 次），仍失败则停止。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from douyin_crawl.batch import read_json, read_jsonl, replace_jsonl  # noqa: E402
from douyin_crawl.crawl_failures import (  # noqa: E402
    apply_crawl_log_failures,
    classify_exc_type,
    failure_record,
    format_failure_log,
)
from douyin_crawl.doctor import resolve_home  # noqa: E402
from douyin_crawl.envnames import (  # noqa: E402
    ENABLE_CDP,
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
from douyin_crawl.merge_comments import load_comment_items, merge_sub_comments_into_batch  # noqa: E402
from douyin_crawl.schema import now_cn  # noqa: E402

CN_TZ = timezone(timedelta(hours=8), name="CST")
RETRY_SLEEP_SEC = 12


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="单独补抓已入库作品的楼中楼")
    parser.add_argument("--batch", required=True, help="批次目录")
    parser.add_argument("--work-id", required=True, help="只需补抓楼中楼的作品 id")
    parser.add_argument("--max-sub-comments", type=int, default=0, help="每帖楼中楼上限，默认读报告")
    parser.add_argument("--max-attempts", type=int, default=3, help="最多尝试次数，默认 3")
    parser.add_argument("--keyword", default="", help="用于请求 Referer，默认读报告")
    parser.add_argument("--mediacrawler-home", default=None)
    parser.add_argument("--login", choices=["qrcode", "cookie"], default="qrcode")
    parser.add_argument("--merge-only", action="store_true", help="只合并已有 raw，不再联网")
    parser.add_argument("--raw", default="", help="--merge-only 时的原始目录")
    args = parser.parse_args(argv)

    batch = Path(args.batch).expanduser().resolve()
    if not (batch / "comments.jsonl").is_file() or not (batch / "report.json").is_file():
        print(f"批次不完整: {batch}", file=sys.stderr)
        return 2

    report = read_json(batch / "report.json")
    limits = report.get("limits") or {}
    max_sub = args.max_sub_comments or int(limits.get("max_sub_comments_per_post") or 20)
    max_first = int(limits.get("max_comments_per_post") or 10)
    keyword = args.keyword or str(report.get("keyword") or "人工智能")
    work_id = str(args.work_id)

    comments = read_jsonl(batch / "comments.jsonl")
    own = [row for row in comments if str(row.get("work_id") or "") == work_id]
    if not own:
        print(f"批次里没有作品 {work_id} 的评论，拒绝补抓以免写错批次。", file=sys.stderr)
        return 2
    level1 = sum(1 for row in own if int(row.get("level") or 1) == 1)
    already_sub = sum(1 for row in own if int(row.get("level") or 1) > 1)
    print(f"批次: {batch}")
    print(f"作品: {work_id}，已有一级评论 {level1}，楼中楼 {already_sub}，本轮每帖最多再补到 {max_sub} 条楼中楼")
    print("不会改写 posts.jsonl，也不会重新下载视频。")

    if args.merge_only:
        raw = Path(args.raw).expanduser().resolve() if args.raw else None
        if raw is None or not raw.exists():
            print("merge-only 需要有效的 --raw 目录", file=sys.stderr)
            return 2
        return _merge_and_book(batch, raw, work_id, max_sub, log_path=None)

    home = Path(resolve_home(args.mediacrawler_home)).expanduser().resolve()
    if not (home / "main.py").is_file():
        print(f"找不到 MediaCrawler: {home}", file=sys.stderr)
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw = batch / "raw" / "refill_sub_comments" / stamp
    raw.mkdir(parents=True, exist_ok=True)
    log_path = batch / "logs" / f"refill_sub_comments_{stamp}.log"
    _setup_logging(log_path)
    print("将打开可见浏览器。若需要登录，请扫码，不要关闭窗口。")
    print(f"原始输出: {raw}")
    print(f"日志: {log_path}")

    code = _crawl(
        home=Path(home),
        raw=raw,
        log_path=log_path,
        work_id=work_id,
        keyword=keyword,
        max_first=max_first,
        max_sub=max_sub,
        max_attempts=max(1, args.max_attempts),
        login=args.login,
    )
    merge_code = _merge_and_book(batch, raw, work_id, max_sub, log_path=log_path, crawl_code=code)
    return merge_code if code == 0 else code


def _setup_logging(log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root.addHandler(handler)
    # 同时写到当前控制台，方便可见窗口里看进度
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    root.addHandler(stream)


def _crawl(
    *,
    home: Path,
    raw: Path,
    log_path: Path,
    work_id: str,
    keyword: str,
    max_first: int,
    max_sub: int,
    max_attempts: int,
    login: str,
) -> int:
    os.environ[ENABLE_CDP] = "0"
    os.environ[MC_HOME] = str(home)
    os.environ[MC_KEYWORDS] = keyword
    os.environ[MC_MAX_NOTES] = "1"
    os.environ[MC_MAX_COMMENTS] = str(max_first)
    os.environ[MC_MAX_SUB_COMMENTS] = str(max_sub)
    os.environ[MC_SUB_COMMENTS] = "1"
    os.environ[MC_SAVE_PATH] = str(raw.resolve())
    os.environ[MC_LOGIN] = login
    os.environ[MC_HEADLESS] = "0"
    os.environ["PYTHONUNBUFFERED"] = "1"

    home = Path(home).expanduser().resolve()
    sys.path.insert(0, str(home))
    os.chdir(home)
    import config  # MediaCrawler 配置
    from douyin_crawl.drivers.mediacrawler_entry import apply_config
    from douyin_crawl.drivers.guards import install_mediacrawler_guards

    apply_config(config, os.environ)
    if hasattr(config, "ENABLE_GET_MEDIA"):
        config.ENABLE_GET_MEDIA = False
    if hasattr(config, "ENABLE_GET_MEIDAS"):
        config.ENABLE_GET_MEIDAS = False
    for note in install_mediacrawler_guards(os.environ):
        print(note)

    from media_platform.douyin.core import DouYinCrawler

    async def _only_target(self):
        _set_keyword(keyword)
        last_error = None
        for attempt in range(1, max_attempts + 1):
            msg = f"[douyin-crawl] 第 {attempt}/{max_attempts} 次补抓楼中楼 work_id={work_id}"
            print(msg)
            logging.getLogger("douyin_crawl").info(msg)
            _reset_sub_cap(self, work_id)
            before = len(getattr(getattr(self, "dy_client", None), "_douyin_comment_failures", []) or [])
            try:
                await self.batch_get_note_comments([work_id])
            except Exception as exc:
                last_error = exc
                line = format_failure_log(
                    work_id,
                    classify_exc_type(type(exc).__name__, str(exc)),
                    type(exc).__name__,
                    str(exc),
                )
                print(line)
                logging.getLogger("douyin_crawl").error(line)
                if attempt < max_attempts:
                    print(f"[douyin-crawl] 等待 {RETRY_SLEEP_SEC} 秒后重试，不会重跑整批。")
                    await asyncio.sleep(RETRY_SLEEP_SEC)
                    continue
                return
            failures = getattr(getattr(self, "dy_client", None), "_douyin_comment_failures", []) or []
            new_failures = failures[before:]
            if new_failures and attempt < max_attempts:
                print(f"[douyin-crawl] 本次仍有 {len(new_failures)} 条楼中楼拉取失败，等待 {RETRY_SLEEP_SEC} 秒后重试。")
                last_error = new_failures[-1]
                await asyncio.sleep(RETRY_SLEEP_SEC)
                continue
            if new_failures:
                print("[douyin-crawl] 已达到最大尝试次数，停止补抓。")
            else:
                print("[douyin-crawl] 本轮补抓请求已结束。")
            return
        if last_error:
            return

    DouYinCrawler.search = _only_target  # type: ignore[method-assign]
    crawler = DouYinCrawler()
    try:
        asyncio.run(crawler.start())
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        line = format_failure_log(
            work_id,
            classify_exc_type(type(exc).__name__, str(exc)),
            type(exc).__name__,
            str(exc),
        )
        print(line, file=sys.stderr)
        logging.getLogger("douyin_crawl").error(line)
        return 3


def _set_keyword(keyword: str) -> None:
    try:
        from var import request_keyword_var, source_keyword_var

        source_keyword_var.set(keyword)
        request_keyword_var.set(keyword)
    except Exception as exc:
        logging.getLogger("douyin_crawl").warning("未能设置 keyword var: %s", exc)


def _reset_sub_cap(crawler, work_id: str) -> None:
    client = getattr(crawler, "dy_client", None)
    if client is None:
        return
    counts = getattr(client, "_douyin_sub_counts", None)
    if isinstance(counts, dict):
        counts.pop(str(work_id), None)


def _merge_and_book(
    batch: Path,
    raw: Path,
    work_id: str,
    max_sub: int,
    log_path: Path | None,
    crawl_code: int = 0,
) -> int:
    items = load_comment_items(raw) if raw.exists() else []
    summary = merge_sub_comments_into_batch(batch, items, work_id, max_sub)
    added_from_log = []
    if log_path and log_path.is_file():
        report = read_json(batch / "report.json")
        added_from_log = apply_crawl_log_failures(batch, log_path, report)
        # apply 已写 report；若没有任何新失败则不会重写，这里再确保最新合并计数已保存
        from douyin_crawl.batch import write_json

        write_json(batch / "report.json", read_json(batch / "report.json"))

    if summary["added"] == 0 and crawl_code != 0:
        _append_failure(
            batch,
            failure_record(
                work_id,
                "connect_error" if crawl_code == 3 else "comment_fetch_error",
                f"单独补抓未能新增楼中楼，crawl_exit_code={crawl_code}",
            ),
        )
    print(
        f"新增楼中楼 {summary['added']} 条。"
        f" comments.jsonl 现有 {summary['comments_total']} 条"
        f"（一级 {summary['comments_level1']}，楼中楼 {summary['comments_sub']}）。"
    )
    if added_from_log:
        print(f"已从本次日志补记 {len(added_from_log)} 条失败账。")
    return 0 if summary["added"] or crawl_code == 0 else 3


def _append_failure(batch: Path, record: dict) -> None:
    path = batch / "failures.jsonl"
    rows = read_jsonl(path)
    key = (str(record.get("work_id") or ""), record.get("stage"), record.get("reason"))
    if any(
        (str(item.get("work_id") or ""), item.get("stage"), item.get("reason")) == key
        for item in rows
    ):
        return
    rows.append(record)
    replace_jsonl(path, rows)
    report_path = batch / "report.json"
    if report_path.is_file():
        report = read_json(report_path)
        report.setdefault("counts", {})["failures"] = len(rows)
        from douyin_crawl.batch import write_json

        write_json(report_path, report)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise
