"""对已有批次里的视频补做流检测，不重新爬取。"""

from __future__ import annotations

import json
from pathlib import Path

from douyin_crawl.assemble import _failed_video, _video_payload
from douyin_crawl.batch import write_json
from douyin_crawl.limits import MIN_VIDEO_BYTES_DEFAULT
from douyin_crawl.schema import now_cn
from douyin_crawl.video_check import assess_video, probe_playable


def revalidate_batch(
    batch_dir: Path,
    *,
    min_video_bytes: int = MIN_VIDEO_BYTES_DEFAULT,
    prober=None,
) -> dict:
    """原地更新 posts.jsonl、alignment.json 和 report.json 中的视频校验结果。"""

    batch_dir = batch_dir.expanduser().resolve()
    posts_path = batch_dir / "posts.jsonl"
    if not posts_path.is_file():
        raise FileNotFoundError(f"找不到 {posts_path}")

    posts = [
        json.loads(line)
        for line in posts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    probe = prober or probe_playable
    alignment = {}
    for post in posts:
        work_id = post.get("work_id") or ""
        video = dict(post.get("video") or {})
        relative = video.get("path")
        path = batch_dir / relative if relative else None
        assessment = assess_video(path, min_bytes=min_video_bytes, prober=probe)
        source = video.get("source") or "mediacrawler"
        if assessment.verified or assessment.reason == "container_only":
            if not relative and path and path.is_file():
                relative = str(Path("videos") / path.name)
            payload = _video_payload(assessment, source, relative or "")
        else:
            payload = _failed_video(assessment, assessment.reason)
            if path is not None and path.is_file() and relative:
                payload["path"] = relative
                payload["source"] = source
                payload["bytes"] = assessment.nbytes
        post["video"] = payload
        alignment[work_id] = {
            "post": True,
            "comment_count": len(post.get("comment_ids") or []),
            "video_status": payload["status"],
            "video_path": payload["path"],
            "video_source": payload["source"],
        }

    _rewrite_jsonl(posts_path, posts)
    write_json(batch_dir / "alignment.json", alignment)

    videos_ok = sum(1 for post in posts if post["video"]["status"] == "ok" and post["video"].get("verified"))
    videos_unverified = sum(1 for post in posts if post["video"]["status"] == "container_only")
    videos_failed = len(posts) - videos_ok - videos_unverified

    report_path = batch_dir / "report.json"
    if report_path.is_file():
        report = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        report = {"schema_version": 1, "batch_id": batch_dir.name, "counts": {}}
    counts = dict(report.get("counts") or {})
    counts["videos_ok"] = videos_ok
    counts["videos_unverified"] = videos_unverified
    counts["videos_failed"] = videos_failed
    # comments 计数保持原值，不在补验时重算，以免误伤已修正的评论表。
    report["counts"] = counts
    report["alignment"] = alignment
    report["revalidated_at"] = now_cn()
    note = report.get("note") or ""
    extra = "已对批次内视频补做流检测；未验证前不得记入 videos_ok。"
    if extra not in note:
        report["note"] = (note + " " + extra).strip()
    write_json(report_path, report)
    return report


def _rewrite_jsonl(path: Path, rows: list[dict]) -> None:
    """补验需要原地更新 posts.jsonl，不走禁止覆盖的 write_jsonl。"""

    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)
