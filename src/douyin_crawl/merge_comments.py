"""把补抓到的楼中楼合并进已有批次，不改原帖和视频文件。"""

from __future__ import annotations

from pathlib import Path

from douyin_crawl.assemble import _comment_row
from douyin_crawl.batch import read_json, read_jsonl, replace_jsonl, write_json
from douyin_crawl.parse_raw import (
    comment_id_of,
    is_comment,
    is_first_level,
    load_records,
    parent_comment_id_of,
    work_id_from_item,
)


def merge_sub_comments_into_batch(
    batch_dir: Path,
    new_items: list[dict],
    work_id: str,
    max_sub_comments: int,
) -> dict:
    """向 comments.jsonl 追加指定作品的新楼中楼（按 comment_id 去重）。

    只保留真实父评论已在本批次（含刚并入的楼中楼）中的记录，不用
    root_fallback。不改写 posts.jsonl，也不动 videos/。
    """

    comments_path = batch_dir / "comments.jsonl"
    comments = read_jsonl(comments_path)
    report = read_json(batch_dir / "report.json")
    alignment = read_json(batch_dir / "alignment.json")
    limits = report.get("limits") or {}
    if max_sub_comments <= 0:
        max_sub_comments = int(limits.get("max_sub_comments_per_post") or 0)

    existing_ids = {row.get("comment_id") for row in comments if row.get("comment_id")}
    own = [row for row in comments if str(row.get("work_id") or "") == work_id]
    kept_ids = {row.get("comment_id") for row in own if row.get("comment_id")}
    current_sub = sum(1 for row in own if int(row.get("level") or 1) > 1)

    by_id = {row.get("comment_id"): row for row in comments if row.get("comment_id")}
    added: list[dict] = []
    skipped_dup = 0
    skipped_first = 0
    skipped_no_parent = 0
    skipped_cap = 0

    candidates: list[dict] = []
    for item in new_items:
        if not isinstance(item, dict):
            continue
        if item.get("schema_version") and item.get("comment_id"):
            row = dict(item)
            row["work_id"] = work_id
            row["aweme_id"] = item.get("aweme_id") or work_id
        else:
            if work_id_from_item(item) and work_id_from_item(item) != work_id:
                continue
            if not (is_comment(item) or comment_id_of(item)):
                continue
            row = _comment_row(item, work_id, by_id)
        comment_id = row.get("comment_id") or comment_id_of(row)
        if not comment_id:
            continue
        row["comment_id"] = comment_id
        if not row.get("parent_comment_id"):
            row["parent_comment_id"] = parent_comment_id_of(row)
        candidates.append(row)

    progress = True
    remaining = list(candidates)
    while remaining and progress:
        progress = False
        still: list[dict] = []
        for row in remaining:
            comment_id = row["comment_id"]
            parent = str(row.get("parent_comment_id") or parent_comment_id_of(row) or "0")
            row["parent_comment_id"] = parent
            if comment_id in existing_ids or comment_id in {item["comment_id"] for item in added}:
                skipped_dup += 1
                continue
            if parent in {"", "0", "None", "null"} or is_first_level(row):
                skipped_first += 1
                continue
            if parent not in kept_ids:
                still.append(row)
                continue
            if current_sub >= max_sub_comments:
                skipped_cap += 1
                continue
            if row.get("level") in (None, 0, 1):
                parent_row = by_id.get(parent)
                parent_level = int(parent_row.get("level") or 1) if parent_row else 1
                row["level"] = parent_level + 1
            added.append(row)
            kept_ids.add(comment_id)
            by_id[comment_id] = row
            existing_ids.add(comment_id)
            current_sub += 1
            progress = True
        remaining = still
        if current_sub >= max_sub_comments:
            skipped_cap += len(remaining)
            remaining = []
            break
    skipped_no_parent = len(remaining)

    if added:
        last_index = max(index for index, row in enumerate(comments) if str(row.get("work_id") or "") == work_id)
        comments = comments[: last_index + 1] + added + comments[last_index + 1 :]
        replace_jsonl(comments_path, comments)

    _refresh_counts(report, alignment, comments)
    write_json(batch_dir / "alignment.json", alignment)
    write_json(batch_dir / "report.json", report)
    return {
        "work_id": work_id,
        "added": len(added),
        "comment_ids": [row["comment_id"] for row in added],
        "skipped_dup": skipped_dup,
        "skipped_first": skipped_first,
        "skipped_no_parent": skipped_no_parent,
        "skipped_cap": skipped_cap,
        "comments_total": len(comments),
        "comments_level1": sum(1 for row in comments if int(row.get("level") or 1) == 1),
        "comments_sub": sum(1 for row in comments if int(row.get("level") or 1) > 1),
    }


def load_comment_items(raw_dir: Path) -> list[dict]:
    records, _failures = load_records(raw_dir)
    return [item for item in records if is_comment(item)]


def _refresh_counts(report: dict, alignment: dict, comments: list[dict]) -> None:
    comments_level1 = sum(1 for row in comments if int(row.get("level") or 1) == 1)
    comments_sub = len(comments) - comments_level1
    counts = report.setdefault("counts", {})
    counts["comments"] = len(comments)
    counts["comments_level1"] = comments_level1
    counts["comments_sub"] = comments_sub
    for work_id, info in alignment.items():
        own = [row for row in comments if str(row.get("work_id") or "") == work_id]
        level1 = sum(1 for row in own if int(row.get("level") or 1) == 1)
        info["comment_count"] = len(own)
        info["comment_count_level1"] = level1
        info["comment_count_sub"] = len(own) - level1
    report["alignment"] = alignment
