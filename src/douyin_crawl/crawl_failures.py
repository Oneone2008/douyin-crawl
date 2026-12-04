"""从采集日志里识别楼中楼/评论拉取失败，并记入 failures.jsonl。

MediaCrawler 的 get_comments 只捕获 DataFetchError。httpx.ConnectError
会变成“Task exception was never retrieved”，进程仍可能以 0 退出。
编排层必须把这类失败补记到账上，不能只看退出码。
"""

from __future__ import annotations

import re
from pathlib import Path

from douyin_crawl.batch import read_json, read_jsonl, replace_jsonl, write_json

FAILURE_LOG_PREFIX = "[douyin-crawl] COMMENT_FETCH_FAILED"

_STRUCTURED_RE = re.compile(
    r"COMMENT_FETCH_FAILED\s+"
    r"work_id=(?P<work_id>\S+)\s+"
    r"reason=(?P<reason>\S+)\s+"
    r"exc_type=(?P<exc_type>\S+)\s+"
    r"detail=(?P<detail>.*)$"
)
_TASK_NAME_RE = re.compile(r"name='(?P<work_id>\d+)'")
_TASK_EXC_RE = re.compile(
    r"exception=(?P<exc_type>[A-Za-z_][A-Za-z0-9_]*)\((?P<detail>.*)\)"
)
_GET_COMMENTS_FAIL_RE = re.compile(
    r"\[DouYinCrawler\.get_comments\] aweme_id:\s*(?P<work_id>\d+)\s+"
    r"get comments failed,\s*error:\s*(?P<detail>.*)$"
)
_CONNECT_LINE_RE = re.compile(
    r"(?P<exc_type>(?:httpx|httpcore)\.[A-Za-z]+Error):\s*(?P<detail>.*)$"
)


def classify_exc_type(name: str, detail: str = "") -> str:
    text = f"{name} {detail}".lower()
    if "connect" in text or "all connection attempts failed" in text:
        return "connect_error"
    if "timeout" in text:
        return "timeout"
    if "datafetch" in text:
        return "data_fetch_error"
    if "never retrieved" in text:
        return "asyncio_unretrieved"
    return "comment_fetch_error"


def failure_record(
    work_id: str | None,
    reason: str,
    detail: str,
    *,
    stage: str = "sub_comments",
    tool: str = "mediacrawler",
) -> dict:
    return {
        "work_id": work_id or None,
        "stage": stage,
        "tool": tool,
        "reason": reason,
        "detail": " ".join(str(detail or "").split()),
    }


def format_failure_log(work_id: str, reason: str, exc_type: str, detail: str) -> str:
    clean = " ".join(str(detail or "").split())
    return (
        f"{FAILURE_LOG_PREFIX} work_id={work_id} reason={reason} "
        f"exc_type={exc_type} detail={clean}"
    )


def parse_crawl_log(text: str) -> list[dict]:
    """从日志中提取评论/楼中楼拉取失败。同一作品同一原因只保留一条。"""

    found: list[dict] = []
    seen: set[tuple] = set()

    def _add(record: dict) -> None:
        key = (str(record.get("work_id") or ""), record.get("reason"), record.get("detail"))
        if key in seen:
            return
        seen.add(key)
        found.append(record)

    for line in text.splitlines():
        structured = _STRUCTURED_RE.search(line)
        if structured:
            work_id = structured.group("work_id")
            if work_id in {"", "-", "None", "null"}:
                work_id = None
            _add(
                failure_record(
                    work_id,
                    structured.group("reason"),
                    f"{structured.group('exc_type')}: {structured.group('detail')}".strip(),
                )
            )

        comments_fail = _GET_COMMENTS_FAIL_RE.search(line)
        if comments_fail:
            detail = comments_fail.group("detail").strip()
            _add(
                failure_record(
                    comments_fail.group("work_id"),
                    classify_exc_type("", detail),
                    detail,
                )
            )

    lines = text.splitlines()
    for index, line in enumerate(lines):
        if "Task exception was never retrieved" not in line:
            continue
        window = "\n".join(lines[index : index + 40])
        name_match = _TASK_NAME_RE.search(window)
        exc_match = _TASK_EXC_RE.search(window)
        connect_match = _CONNECT_LINE_RE.search(window)
        work_id = name_match.group("work_id") if name_match else None
        if exc_match:
            exc_type = exc_match.group("exc_type")
            detail = exc_match.group("detail").strip().strip("'\"")
        elif connect_match:
            exc_type = connect_match.group("exc_type").rsplit(".", 1)[-1]
            detail = connect_match.group("detail").strip()
        else:
            exc_type = "Exception"
            detail = "Task exception was never retrieved"
        reason = classify_exc_type(exc_type, detail)
        summary = (
            f"{exc_type}: {detail}；未等待的 asyncio 任务异常"
            "（Task exception was never retrieved），进程仍可能以 0 退出"
        )
        _add(failure_record(work_id, reason, summary))

    return found


def apply_crawl_log_failures(
    batch_dir: Path,
    log_path: Path | None = None,
    report: dict | None = None,
) -> list[dict]:
    """把日志里的评论/楼中楼失败合并进 failures.jsonl，并更新 report 计数。"""

    log_path = log_path or (batch_dir / "logs" / "mediacrawler.log")
    if not log_path.is_file():
        return []
    text = log_path.read_text(encoding="utf-8", errors="replace")
    extracted = parse_crawl_log(text)
    if not extracted:
        return []

    failures_path = batch_dir / "failures.jsonl"
    existing = read_jsonl(failures_path)
    seen = {_dedupe_key(item) for item in existing}
    added: list[dict] = []
    for item in extracted:
        key = _dedupe_key(item)
        if key in seen:
            continue
        seen.add(key)
        existing.append(item)
        added.append(item)
    if not added:
        return []

    replace_jsonl(failures_path, existing)
    if report is None:
        report_path = batch_dir / "report.json"
        if report_path.is_file():
            report = read_json(report_path)
        else:
            return added
    counts = report.setdefault("counts", {})
    counts["failures"] = len(existing)
    write_json(batch_dir / "report.json", report)
    return added


def _dedupe_key(item: dict) -> tuple:
    return (
        str(item.get("work_id") or ""),
        str(item.get("stage") or ""),
        str(item.get("reason") or ""),
    )
