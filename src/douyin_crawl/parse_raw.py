"""从 MediaCrawler 的 json/jsonl 原始目录里读作品和评论。

楼中楼可以进入规范化评论表，但必须保留真实的 parent_comment_id。
没有匹配到本批次原帖的评论不进入 comments.jsonl。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from douyin_crawl.schema import as_text, to_cn_iso

_ID_RE = re.compile(r"^\d{8,25}$")
_VIDEO_EXT = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".flv", ".ts"}
_EMPTY_PARENT = {"", "0", "None", "null"}
# 只认立即父评论，不用根评论/根帖顶替。
_PARENT_KEYS = ("parent_comment_id", "reply_id", "reply_comment_id")
_ROOT_FALLBACK_KEYS = ("root_comment_id", "root_cid", "root_id")


class ParseIssue(Exception):
    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def _loads_line(line: str, source: str, line_no: int, failures: list[dict]) -> dict | None:
    try:
        value = json.loads(line)
    except json.JSONDecodeError as exc:
        failures.append(
            {
                "work_id": None,
                "stage": "parse",
                "tool": "pipeline",
                "reason": "bad_json",
                "detail": f"{source}:{line_no} {exc.msg}",
            }
        )
        return None
    if isinstance(value, dict):
        return value
    failures.append(
        {
            "work_id": None,
            "stage": "parse",
            "tool": "pipeline",
            "reason": "bad_json",
            "detail": f"{source}:{line_no} 不是对象",
        }
    )
    return None


def load_records(raw_dir: Path) -> tuple[list[dict], list[dict]]:
    """返回 (记录列表, 解析失败)。记录保持文件名和行序。"""

    records: list[dict] = []
    failures: list[dict] = []
    if not raw_dir.exists():
        return records, failures
    files = [
        path
        for path in raw_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in {".json", ".jsonl"}
    ]
    for path in sorted(files):
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix.lower() == ".jsonl":
            for index, line in enumerate(text.splitlines(), start=1):
                if not line.strip():
                    continue
                item = _loads_line(line, str(path), index, failures)
                if item is not None:
                    records.append(item)
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            failures.append(
                {
                    "work_id": None,
                    "stage": "parse",
                    "tool": "pipeline",
                    "reason": "bad_json",
                    "detail": f"{path} {exc.msg}",
                }
            )
            continue
        if isinstance(payload, list):
            records.extend(item for item in payload if isinstance(item, dict))
        elif isinstance(payload, dict) and _looks_like_item(payload):
            records.append(payload)
        elif isinstance(payload, dict):
            for value in payload.values():
                if isinstance(value, list):
                    records.extend(item for item in value if isinstance(item, dict))
    return records, failures


def _looks_like_item(item: dict) -> bool:
    keys = {"aweme_id", "item_id", "comment_id", "cid", "awemeId"}
    return any(key in item for key in keys)


def is_comment(item: dict) -> bool:
    return bool(as_text(item.get("comment_id")) or as_text(item.get("cid")))


def work_id_from_item(item: dict) -> str:
    for key in ("aweme_id", "awemeId", "item_id", "itemId"):
        text = as_text(item.get(key))
        if text:
            return text.strip()
    return ""


def is_safe_work_id(work_id: str) -> bool:
    return bool(_ID_RE.fullmatch(work_id))


def comment_id_of(item: dict) -> str:
    return as_text(item.get("comment_id")) or as_text(item.get("cid")) or ""


def parent_comment_id_of(item: dict) -> str:
    """返回真实父评论 id。不用 root_comment_id 等根评论字段顶替。"""

    comment_id = comment_id_of(item)
    for key in _PARENT_KEYS:
        if key not in item or item.get(key) is None:
            continue
        text = str(item.get(key)).strip()
        if text in _EMPTY_PARENT:
            return "0"
        if comment_id and text == comment_id:
            return "0"
        return text
    # 有根评论字段但不能当父评论用；没有立即父字段时仍视为一级。
    return "0"


def is_first_level(item: dict) -> bool:
    return parent_comment_id_of(item) == "0"


def comment_level(item: dict, by_id: dict[str, dict] | None = None) -> int:
    """按真实父链计算层级。父评论不在本批时，至少记为 2，不改写 parent。"""

    parent = parent_comment_id_of(item)
    comment_id = comment_id_of(item)
    if parent == "0" or (comment_id and parent == comment_id):
        return 1
    depth = 1
    seen = {comment_id} if comment_id else set()
    current = parent
    source = by_id or {}
    while current not in _EMPTY_PARENT and current not in seen:
        seen.add(current)
        depth += 1
        parent_item = source.get(current)
        if parent_item is None:
            return depth
        current = parent_comment_id_of(parent_item)
    return depth


def post_text(item: dict) -> str:
    for key in ("desc", "title", "content"):
        text = as_text(item.get(key))
        if text:
            return text
    return ""


def comment_text(item: dict) -> str:
    for key in ("content", "text"):
        text = as_text(item.get(key))
        if text:
            return text
    return ""


def published_at(item: dict) -> str | None:
    return to_cn_iso(item.get("create_time"))


def candidate_videos(raw_dir: Path) -> dict[str, list[Path]]:
    """按作品 id 收集可能的视频文件。图片扩展名直接跳过。"""

    found: dict[str, list[Path]] = {}
    if not raw_dir.exists():
        return found
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _VIDEO_EXT:
            continue
        work_id = _id_near_path(path)
        if work_id:
            found.setdefault(work_id, []).append(path)
    return found


def _id_near_path(path: Path) -> str | None:
    for part in reversed(path.parts):
        if is_safe_work_id(part):
            return part
    match = re.search(r"(\d{8,25})", path.stem)
    if match and is_safe_work_id(match.group(1)):
        return match.group(1)
    return None
