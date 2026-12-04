"""把原始作品、评论和视频按 work_id 对齐，写入一个新批次。"""

from __future__ import annotations

import shutil
from pathlib import Path

from douyin_crawl.batch import append_index, write_json, write_jsonl
from douyin_crawl.limits import TRIAL_DEFAULT_SUB_COMMENTS
from douyin_crawl.parse_raw import (
    candidate_videos,
    comment_id_of,
    comment_level,
    comment_text,
    is_comment,
    is_first_level,
    is_safe_work_id,
    load_records,
    parent_comment_id_of,
    post_text,
    published_at,
    work_id_from_item,
)
from douyin_crawl.schema import SCHEMA_VERSION, as_text, now_cn
from douyin_crawl.video_check import VideoAssessment, assess_video
from douyin_crawl.fallback import page_url_for

_EXT = {"mp4": ".mp4", "webm": ".webm", "flv": ".flv"}


def assemble_batch(
    *,
    raw_dir: Path,
    batch_dir: Path,
    keyword: str,
    max_posts: int,
    max_comments_per_post: int,
    min_video_bytes: int,
    collected_at: str | None = None,
    fallback=None,
    prober=None,
    copy_raw: bool = True,
    max_sub_comments_per_post: int = TRIAL_DEFAULT_SUB_COMMENTS,
    include_sub_comments: bool = True,
) -> dict:
    """整理一个批次。posts.jsonl 已存在时拒绝覆盖。"""

    if (batch_dir / "posts.jsonl").exists():
        raise FileExistsError(f"{batch_dir} 已有规范化结果，请新建批次，不要覆盖。")

    collected = collected_at or now_cn()
    stored_raw = _store_raw(raw_dir, batch_dir) if copy_raw else raw_dir
    records, failures = load_records(stored_raw)
    posts_raw, comments_raw, _ = _split(records)
    posts_raw, duplicate_posts = _dedupe_posts(posts_raw)
    kept_posts = posts_raw[:max_posts]
    truncated_posts = [work_id_from_item(item) for item in posts_raw[max_posts:]]

    videos = candidate_videos(stored_raw)
    comment_rows: list[dict] = []
    orphan_rows: list[dict] = []
    comments_by_work: dict[str, list[dict]] = {}
    seen_comment_ids: set[str] = set()
    skipped_sub = 0
    for item in comments_raw:
        comment_id = comment_id_of(item)
        if comment_id and comment_id in seen_comment_ids:
            continue
        if comment_id:
            seen_comment_ids.add(comment_id)
        work_id = work_id_from_item(item)
        comments_by_work.setdefault(work_id, []).append(item)

    post_rows = []
    alignment = {}
    for item in kept_posts:
        work_id = work_id_from_item(item)
        if not is_safe_work_id(work_id):
            failures.append(
                {
                    "work_id": work_id or None,
                    "stage": "parse",
                    "tool": "pipeline",
                    "reason": "bad_work_id",
                    "detail": "作品 id 不是 8 到 25 位数字，已跳过对齐",
                }
            )
            continue
        own_comments = comments_by_work.get(work_id, [])
        kept_comments, skipped, truncated_first, truncated_sub = _select_comments(
            own_comments,
            max_comments_per_post,
            max_sub_comments_per_post,
            include_sub_comments,
        )
        skipped_sub += skipped
        by_id = {comment_id_of(comment): comment for comment in kept_comments if comment_id_of(comment)}
        comment_ids = []
        for comment in kept_comments:
            row = _comment_row(comment, work_id, by_id)
            comment_rows.append(row)
            comment_ids.append(row["comment_id"])
        if truncated_first:
            failures.append(
                {
                    "work_id": work_id,
                    "stage": "comments",
                    "tool": "pipeline",
                    "reason": "truncated_by_limit",
                    "detail": f"另有 {truncated_first} 条一级评论留在原始文件，未写入本批次规范化表",
                }
            )
        if truncated_sub:
            failures.append(
                {
                    "work_id": work_id,
                    "stage": "comments",
                    "tool": "pipeline",
                    "reason": "truncated_sub_by_limit",
                    "detail": f"另有 {truncated_sub} 条楼中楼因每帖上限留在原始文件，未写入 comments.jsonl",
                }
            )
        video_info, video_failures = _resolve_video(
            work_id=work_id,
            item=item,
            candidates=videos.get(work_id, []),
            batch_dir=batch_dir,
            min_video_bytes=min_video_bytes,
            fallback=fallback,
            prober=prober,
        )
        failures.extend(video_failures)
        row = _post_row(item, work_id, collected, keyword, video_info, comment_ids)
        post_rows.append(row)
        alignment[work_id] = {
            "post": True,
            "comment_count": len(comment_ids),
            "video_status": video_info["status"],
            "video_path": video_info["path"],
            "video_source": video_info["source"],
        }

    known_ids = {row["work_id"] for row in post_rows}
    for work_id, items in comments_by_work.items():
        if work_id in known_ids:
            continue
        if not is_safe_work_id(work_id):
            failures.append(
                {
                    "work_id": work_id or None,
                    "stage": "comments",
                    "tool": "pipeline",
                    "reason": "bad_work_id",
                    "detail": "评论缺少可用的作品 id，原始行仍留在 raw/",
                }
            )
            continue
        by_id = {comment_id_of(comment): comment for comment in items if comment_id_of(comment)}
        kept_orphans = []
        for comment in items:
            if not include_sub_comments and not is_first_level(comment):
                skipped_sub += 1
                continue
            kept_orphans.append(_comment_row(comment, work_id, by_id))
        orphan_rows.extend(kept_orphans)
        failures.append(
            {
                "work_id": work_id,
                "stage": "comments",
                "tool": "pipeline",
                "reason": "orphan_comment",
                "detail": f"这些评论没有匹配到本批次的原帖，已写入 orphan_comments.jsonl（{len(kept_orphans)} 条），未进入 comments.jsonl",
            }
        )

    for work_id in truncated_posts:
        failures.append(
            {
                "work_id": work_id,
                "stage": "search",
                "tool": "pipeline",
                "reason": "truncated_by_limit",
                "detail": "超出本次作品条数上限。原始记录仍在 raw/，未从磁盘删除",
            }
        )
    if duplicate_posts:
        failures.append(
            {
                "work_id": None,
                "stage": "parse",
                "tool": "pipeline",
                "reason": "duplicate_post",
                "detail": "重复作品 id: " + ",".join(duplicate_posts),
            }
        )

    write_jsonl(batch_dir / "posts.jsonl", post_rows)
    write_jsonl(batch_dir / "comments.jsonl", comment_rows)
    if orphan_rows:
        write_jsonl(batch_dir / "orphan_comments.jsonl", orphan_rows)
    write_jsonl(batch_dir / "failures.jsonl", failures)
    videos_ok = sum(1 for row in post_rows if row["video"]["status"] == "ok" and row["video"].get("verified"))
    videos_unverified = sum(
        1 for row in post_rows if row["video"]["status"] == "container_only"
    )
    comments_level1 = sum(1 for row in comment_rows if row.get("level") == 1)
    comments_sub = len(comment_rows) - comments_level1
    report = {
        "schema_version": SCHEMA_VERSION,
        "batch_id": batch_dir.name,
        "keyword": keyword,
        "collected_at": collected,
        "limits": {
            "max_posts": max_posts,
            "max_comments_per_post": max_comments_per_post,
            "max_sub_comments_per_post": max_sub_comments_per_post,
            "sub_comments": bool(include_sub_comments and max_sub_comments_per_post > 0),
            "min_video_bytes": min_video_bytes,
        },
        "counts": {
            "posts": len(post_rows),
            "comments": len(comment_rows),
            "comments_level1": comments_level1,
            "comments_sub": comments_sub,
            "orphan_comments": len(orphan_rows),
            "videos_ok": videos_ok,
            "videos_unverified": videos_unverified,
            "videos_failed": len(post_rows) - videos_ok - videos_unverified,
            "sub_comments_skipped": skipped_sub,
            "failures": len(failures),
        },
        "alignment": alignment,
        "note": "封面图不会记为视频成功。未用 ffprobe 验证视频流前，不得记入 videos_ok。comments.jsonl 只含已入库原帖的评论；楼中楼保留真实 parent_comment_id，不用根评论顶替。孤儿评论在 orphan_comments.jsonl 或 raw/。",
    }
    write_json(batch_dir / "alignment.json", alignment)
    write_json(batch_dir / "report.json", report)
    append_index(
        batch_dir.parent,
        {
            "batch_id": batch_dir.name,
            "keyword": keyword,
            "collected_at": collected,
            "posts": len(post_rows),
            "comments": len(comment_rows),
            "videos_ok": videos_ok,
        },
    )
    return report


def _select_comments(
    items: list[dict],
    max_first: int,
    max_sub: int,
    include_sub: bool,
) -> tuple[list[dict], int, int, int]:
    first = [item for item in items if is_first_level(item)]
    kept_first = first[:max_first]
    truncated_first = len(first) - len(kept_first)
    kept = list(kept_first)
    kept_ids = {comment_id_of(item) for item in kept_first if comment_id_of(item)}
    skipped = 0
    truncated_sub = 0
    if not include_sub or max_sub <= 0:
        skipped += sum(1 for item in items if not is_first_level(item))
        return kept, skipped, truncated_first, 0

    remaining = [item for item in items if not is_first_level(item)]
    progress = True
    while remaining and progress:
        progress = False
        still: list[dict] = []
        sub_count = len(kept) - len(kept_first)
        for item in remaining:
            parent = parent_comment_id_of(item)
            if parent not in kept_ids:
                still.append(item)
                continue
            if sub_count >= max_sub:
                still.append(item)
                continue
            kept.append(item)
            cid = comment_id_of(item)
            if cid:
                kept_ids.add(cid)
            sub_count += 1
            progress = True
        remaining = still
        if sub_count >= max_sub:
            break
    for item in remaining:
        parent = parent_comment_id_of(item)
        if parent in kept_ids:
            truncated_sub += 1
        else:
            skipped += 1
    return kept, skipped, truncated_first, truncated_sub


def _store_raw(raw_dir: Path, batch_dir: Path) -> Path:
    dest = batch_dir / "raw" / "mediacrawler"
    if not raw_dir.exists():
        dest.mkdir(parents=True, exist_ok=True)
        return dest
    try:
        raw_dir.resolve().relative_to(dest.resolve())
        return raw_dir
    except ValueError:
        pass
    if dest.resolve() == raw_dir.resolve():
        return raw_dir
    dest.mkdir(parents=True, exist_ok=True)
    # 只复制，不删除来源目录里的旧文件。
    shutil.copytree(raw_dir, dest, dirs_exist_ok=True)
    return dest


def _split(records: list[dict]) -> tuple[list[dict], list[dict], int]:
    posts = []
    comments = []
    for item in records:
        if is_comment(item):
            comments.append(item)
        elif work_id_from_item(item):
            posts.append(item)
    return posts, comments, 0


def _dedupe_posts(posts: list[dict]) -> tuple[list[dict], list[str]]:
    chosen: dict[str, dict] = {}
    order: list[str] = []
    duplicates: list[str] = []
    for item in posts:
        work_id = work_id_from_item(item)
        if work_id not in chosen:
            chosen[work_id] = item
            order.append(work_id)
            continue
        duplicates.append(work_id)
        if len(post_text(item)) > len(post_text(chosen[work_id])):
            chosen[work_id] = item
    return [chosen[work_id] for work_id in order], duplicates


def _post_row(item, work_id, collected, keyword, video_info, comment_ids) -> dict:
    item_id = as_text(item.get("item_id")) or work_id
    aweme_id = as_text(item.get("aweme_id")) or work_id
    url = as_text(item.get("aweme_url")) or f"https://www.douyin.com/video/{work_id}"
    return {
        "schema_version": SCHEMA_VERSION,
        "work_id": work_id,
        "aweme_id": aweme_id,
        "item_id": item_id,
        "text": post_text(item),
        "published_at": published_at(item),
        "collected_at": collected,
        "aweme_url": url,
        "aweme_type": as_text(item.get("aweme_type")),
        "nickname": as_text(item.get("nickname")),
        "liked_count": as_text(item.get("liked_count")),
        "collected_count": as_text(item.get("collected_count")),
        "comment_count": as_text(item.get("comment_count")),
        "share_count": as_text(item.get("share_count")),
        "cover_url": as_text(item.get("cover_url")),
        "video_download_url": as_text(item.get("video_download_url")),
        "source_keyword": as_text(item.get("source_keyword")) or keyword,
        "video": video_info,
        "comment_ids": comment_ids,
    }


def _comment_row(item: dict, work_id: str, by_id: dict | None = None) -> dict:
    comment_id = comment_id_of(item)
    parent = parent_comment_id_of(item)
    return {
        "schema_version": SCHEMA_VERSION,
        "work_id": work_id,
        "aweme_id": as_text(item.get("aweme_id")) or work_id,
        "comment_id": comment_id,
        "text": comment_text(item),
        "published_at": published_at(item),
        "parent_comment_id": parent,
        "level": comment_level(item, by_id),
        "like_count": as_text(item.get("like_count") if "like_count" in item else item.get("digg_count")),
        "sub_comment_count": as_text(item.get("sub_comment_count") or item.get("reply_comment_total") or 0),
        "nickname": as_text(item.get("nickname")),
    }


def _resolve_video(
    *,
    work_id: str,
    item: dict,
    candidates: list[Path],
    batch_dir: Path,
    min_video_bytes: int,
    fallback,
    prober,
) -> tuple[dict, list[dict]]:
    failures: list[dict] = []
    primary = _best_candidate(candidates, min_video_bytes, prober)
    if primary is not None and primary[1].verified:
        path = _place_video(primary[0], batch_dir, work_id, primary[1])
        return _video_payload(primary[1], "mediacrawler", path), failures

    placed_unverified = None
    if primary is not None and primary[1].reason == "container_only":
        relative = _place_video(primary[0], batch_dir, work_id, primary[1])
        placed_unverified = (relative, primary[1], "mediacrawler")
        failures.append(
            {
                "work_id": work_id,
                "stage": "video",
                "tool": "mediacrawler",
                "reason": "container_only",
                "detail": f"仅确认了容器特征，尚未验证视频流: {primary[0].name}，{primary[1].nbytes} 字节。尝试回退补下",
            }
        )
    elif primary is not None:
        failures.append(
            {
                "work_id": work_id,
                "stage": "video",
                "tool": "mediacrawler",
                "reason": primary[1].reason,
                "detail": f"主视频不合格: {primary[0].name}，{primary[1].nbytes} 字节",
            }
        )
    else:
        failures.append(
            {
                "work_id": work_id,
                "stage": "video",
                "tool": "mediacrawler",
                "reason": "missing",
                "detail": "没有找到该作品的视频文件。封面不会当作视频。",
            }
        )

    if fallback is None:
        if placed_unverified is not None:
            relative, assessment, source = placed_unverified
            return _video_payload(assessment, source, relative), failures
        return _failed_video(primary[1] if primary else None, "missing"), failures

    raw_url = as_text(item.get("aweme_url"))
    page_url = page_url_for(work_id, raw_url)
    dest = batch_dir / "raw" / "fallback" / work_id
    result = fallback.download(work_id=work_id, page_url=page_url, dest_dir=dest)
    for attempt in result.attempts:
        if not attempt.get("ok"):
            failures.append(
                {
                    "work_id": work_id,
                    "stage": "fallback",
                    "tool": attempt.get("tool") or "fallback",
                    "reason": "fallback_failed",
                    "detail": attempt.get("detail") or "",
                }
            )
    if result.path is None:
        if placed_unverified is not None:
            relative, assessment, source = placed_unverified
            return _video_payload(assessment, source, relative), failures
        return _failed_video(primary[1] if primary else None, "fallback_failed"), failures

    assessment = assess_video(result.path, min_bytes=min_video_bytes, prober=prober or _default_prober())
    if assessment.verified or assessment.reason == "container_only":
        placed = _place_video(result.path, batch_dir, work_id, assessment)
        if not assessment.verified:
            failures.append(
                {
                    "work_id": work_id,
                    "stage": "fallback",
                    "tool": result.tool,
                    "reason": "container_only",
                    "detail": "回退下载的文件也尚未验证视频流，未记为 videos_ok",
                }
            )
        return _video_payload(assessment, result.tool, placed), failures
    failures.append(
        {
            "work_id": work_id,
            "stage": "fallback",
            "tool": result.tool,
            "reason": assessment.reason,
            "detail": "回退下载的文件仍不是可用视频，未把它记为成功",
        }
    )
    if placed_unverified is not None:
        relative, previous, source = placed_unverified
        return _video_payload(previous, source, relative), failures
    return _failed_video(assessment, assessment.reason), failures


def _default_prober():
    from douyin_crawl.video_check import probe_playable

    return probe_playable


def _best_candidate(candidates, min_bytes, prober):
    if not candidates:
        return None
    assessed = []
    probe = prober or _default_prober()
    for path in candidates:
        assessed.append((path, assess_video(path, min_bytes=min_bytes, prober=probe)))
    verified = [item for item in assessed if item[1].verified]
    if verified:
        return max(verified, key=lambda item: item[1].nbytes)
    containers = [item for item in assessed if item[1].reason == "container_only"]
    if containers:
        return max(containers, key=lambda item: item[1].nbytes)
    return max(assessed, key=lambda item: item[1].nbytes)


def _place_video(src: Path, batch_dir: Path, work_id: str, assessment: VideoAssessment) -> str:
    ext = _EXT.get(assessment.container, ".mp4")
    relative = f"videos/{work_id}{ext}"
    dest = batch_dir / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    return relative


def _video_payload(assessment: VideoAssessment, source: str, path: str) -> dict:
    status = "ok" if assessment.verified else "container_only"
    if assessment.reason == "container_only":
        status = "container_only"
    if not assessment.verified and assessment.reason not in {"ok", "container_only"}:
        status = "failed"
    return {
        "status": status,
        "path": path,
        "source": source,
        "bytes": assessment.nbytes,
        "reason": assessment.reason,
        "playable": assessment.playable,
        "duration_sec": assessment.duration_sec,
        "probe_tool": assessment.probe_tool,
        "verified": assessment.verified,
    }


def _failed_video(assessment: VideoAssessment | None, reason: str) -> dict:
    return {
        "status": "failed",
        "path": None,
        "source": None,
        "bytes": 0 if assessment is None else assessment.nbytes,
        "reason": reason if assessment is None else assessment.reason,
        "playable": False,
        "duration_sec": None,
        "probe_tool": "none" if assessment is None else assessment.probe_tool,
        "verified": False,
    }
