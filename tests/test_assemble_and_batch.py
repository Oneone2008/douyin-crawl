import json
from pathlib import Path

import pytest

from douyin_crawl.assemble import assemble_batch
from douyin_crawl.batch import create_batch_dir
from douyin_crawl.fallback import FallbackResult

POST_OK = "7111111111111111111"
POST_BAD = "7222222222222222222"
POST_COVER = "7333333333333333333"
ORPHAN = "7444444444444444444"


def _ftyp(size: int = 128) -> bytes:
    header = b"\x00\x00\x00\x18ftypisom"
    return header + b"\x00" * (size - len(header))


def _write_raw(root: Path) -> None:
    folder = root / "douyin" / "jsonl"
    folder.mkdir(parents=True)
    posts = [
        {
            "aweme_id": POST_OK,
            "item_id": POST_OK,
            "desc": "可用视频的原帖正文",
            "create_time": 1760000000,
            "nickname": "甲",
            "liked_count": "3",
            "comment_count": "2",
            "share_count": "1",
            "collected_count": "0",
            "aweme_type": "4",
            "aweme_url": f"https://www.douyin.com/video/{POST_OK}",
            "cover_url": "https://example.invalid/cover.jpg",
            "source_keyword": "人工智能",
        },
        {
            "aweme_id": POST_BAD,
            "item_id": POST_BAD,
            "desc": "主文件是封面，需要回退",
            "create_time": 1760001000,
            "nickname": "乙",
            "aweme_url": f"https://www.douyin.com/video/{POST_BAD}",
            "cover_url": "https://example.invalid/only-cover.jpg",
            "source_keyword": "人工智能",
        },
        {
            "aweme_id": POST_COVER,
            "item_id": POST_COVER,
            "desc": "只有封面图，回退也没有视频",
            "create_time": 1760002000,
            "nickname": "丙",
            "aweme_url": f"https://evil.example/steal/{POST_COVER}",
            "cover_url": "https://example.invalid/cover-only.jpg",
            "source_keyword": "人工智能",
        },
    ]
    comments = [
        {
            "comment_id": "c-first",
            "aweme_id": POST_OK,
            "content": "一级评论",
            "create_time": 1760003000,
            "parent_comment_id": "0",
            "nickname": "评",
            "like_count": "4",
            "sub_comment_count": "1",
        },
        {
            "comment_id": "c-sub",
            "aweme_id": POST_OK,
            "content": "这是二级评论",
            "create_time": 1760004000,
            "parent_comment_id": "c-first",
            "root_comment_id": "c-first",
            "nickname": "回",
        },
        {
            "comment_id": "c-sub2",
            "aweme_id": POST_OK,
            "content": "这是三级评论，父评论必须是 c-sub，不能用根评论顶替",
            "create_time": 1760004500,
            "reply_id": "c-sub",
            "root_comment_id": "c-first",
            "nickname": "再回",
        },
        {
            "comment_id": "c-orphan",
            "aweme_id": ORPHAN,
            "content": "没有原帖的评论不应写入 comments.jsonl",
            "create_time": 1760005000,
            "parent_comment_id": "0",
        },
        {
            "comment_id": "c-orphan-sub",
            "aweme_id": ORPHAN,
            "content": "孤儿帖的楼中楼也不进 comments.jsonl",
            "create_time": 1760005100,
            "parent_comment_id": "c-orphan",
        },
    ]
    (folder / "search_contents.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in posts),
        encoding="utf-8",
    )
    (folder / "search_comments.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in comments),
        encoding="utf-8",
    )
    ok_dir = root / "douyin" / "media" / POST_OK
    ok_dir.mkdir(parents=True)
    (ok_dir / "video.mp4").write_bytes(_ftyp())
    (ok_dir / "cover.jpg").write_bytes(b"\xff\xd8\xff" + b"\x22" * 300)
    bad_dir = root / "douyin" / "videos" / POST_BAD
    bad_dir.mkdir(parents=True)
    (bad_dir / "video.mp4").write_bytes(b"\xff\xd8\xff" + b"\x33" * 500)
    cover_dir = root / "douyin" / "media" / POST_COVER
    cover_dir.mkdir(parents=True)
    (cover_dir / "cover.jpg").write_bytes(b"\xff\xd8\xff" + b"\x44" * 500)


class FakeFallback:
    def __init__(self):
        self.urls = []

    def download(self, *, work_id, page_url, dest_dir):
        self.urls.append((work_id, page_url))
        dest_dir.mkdir(parents=True, exist_ok=True)
        if work_id == POST_BAD:
            target = dest_dir / f"{work_id}.mp4"
            target.write_bytes(_ftyp())
            (dest_dir / "cover.jpg").write_bytes(b"\xff\xd8\xff" + b"\x55" * 50)
            return FallbackResult("f2", target, "ok", [{"tool": "f2", "ok": True, "detail": "ok"}])
        return FallbackResult(
            "yt-dlp",
            None,
            "没有视频",
            [{"tool": "f2", "ok": False, "detail": "未得到视频"}, {"tool": "yt-dlp", "ok": False, "detail": "没有视频"}],
        )


def _prober(path: Path):
    data = path.read_bytes()[:12]
    if len(data) >= 8 and data[4:8] == b"ftyp":
        return True, 1.25, "fake"
    return False, None, "fake"


def _unverified_prober(path: Path):
    return None, None, "none"


def test_aligns_by_work_id_and_rejects_cover(tmp_path):
    raw = tmp_path / "raw"
    _write_raw(raw)
    out = tmp_path / "batches"
    fallback = FakeFallback()
    batch = create_batch_dir(out, "人工智能")
    report = assemble_batch(
        raw_dir=raw,
        batch_dir=batch,
        keyword="人工智能",
        max_posts=5,
        max_comments_per_post=10,
        min_video_bytes=64,
        fallback=fallback,
        prober=_prober,
    )
    posts = [json.loads(line) for line in (batch / "posts.jsonl").read_text(encoding="utf-8").splitlines()]
    comments = [
        json.loads(line) for line in (batch / "comments.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    by_id = {item["work_id"]: item for item in posts}
    assert set(by_id) == {POST_OK, POST_BAD, POST_COVER}
    assert by_id[POST_OK]["video"]["status"] == "ok"
    assert by_id[POST_OK]["video"]["verified"] is True
    assert by_id[POST_OK]["video"]["source"] == "mediacrawler"
    assert by_id[POST_OK]["video"]["path"] == f"videos/{POST_OK}.mp4"
    assert by_id[POST_OK]["comment_ids"] == ["c-first", "c-sub", "c-sub2"]
    assert by_id[POST_OK]["text"] == "可用视频的原帖正文"
    assert (batch / by_id[POST_OK]["video"]["path"]).is_file()

    assert by_id[POST_BAD]["video"]["status"] == "ok"
    assert by_id[POST_BAD]["video"]["source"] == "f2"
    assert by_id[POST_BAD]["work_id"] == POST_BAD

    assert by_id[POST_COVER]["video"]["status"] == "failed"
    assert by_id[POST_COVER]["video"]["path"] is None
    assert by_id[POST_COVER]["cover_url"].endswith("cover-only.jpg")

    comment_ids = [item["comment_id"] for item in comments]
    assert comment_ids == ["c-first", "c-sub", "c-sub2"]
    assert "c-orphan" not in comment_ids
    by_comment = {item["comment_id"]: item for item in comments}
    assert by_comment["c-first"]["level"] == 1
    assert by_comment["c-first"]["parent_comment_id"] == "0"
    assert by_comment["c-sub"]["level"] == 2
    assert by_comment["c-sub"]["parent_comment_id"] == "c-first"
    assert by_comment["c-sub2"]["level"] == 3
    assert by_comment["c-sub2"]["parent_comment_id"] == "c-sub"
    assert report["counts"]["comments"] == 3
    assert report["counts"]["comments_level1"] == 1
    assert report["counts"]["comments_sub"] == 2
    assert report["counts"]["orphan_comments"] == 2
    assert report["counts"]["sub_comments_skipped"] == 0
    assert report["counts"]["videos_ok"] == 2
    orphans = [
        json.loads(line)
        for line in (batch / "orphan_comments.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [item["comment_id"] for item in orphans] == ["c-orphan", "c-orphan-sub"]
    assert orphans[1]["parent_comment_id"] == "c-orphan"
    reasons = {item["reason"] for item in _failures(batch)}
    assert "image_or_cover" in reasons or "missing" in reasons
    assert "orphan_comment" in reasons
    assert any("未进入 comments.jsonl" in item["detail"] for item in _failures(batch) if item["reason"] == "orphan_comment")
    assert any(work_id == POST_COVER and "douyin.com/video/" + POST_COVER in url for work_id, url in fallback.urls)
    assert all("evil.example" not in url for _, url in fallback.urls)

    with pytest.raises(FileExistsError):
        assemble_batch(
            raw_dir=raw,
            batch_dir=batch,
            keyword="人工智能",
            max_posts=5,
            max_comments_per_post=10,
            min_video_bytes=64,
            fallback=fallback,
            prober=_prober,
            copy_raw=False,
        )


def test_unverified_container_is_not_videos_ok(tmp_path):
    raw = tmp_path / "raw"
    _write_raw(raw)
    out = tmp_path / "batches"
    fallback = FakeFallback()
    batch = create_batch_dir(out, "人工智能")
    report = assemble_batch(
        raw_dir=raw,
        batch_dir=batch,
        keyword="人工智能",
        max_posts=5,
        max_comments_per_post=10,
        min_video_bytes=64,
        fallback=fallback,
        prober=_unverified_prober,
    )
    posts = [json.loads(line) for line in (batch / "posts.jsonl").read_text(encoding="utf-8").splitlines()]
    by_id = {item["work_id"]: item for item in posts}
    assert by_id[POST_OK]["video"]["status"] == "container_only"
    assert by_id[POST_OK]["video"]["verified"] is False
    assert by_id[POST_OK]["video"]["path"] == f"videos/{POST_OK}.mp4"
    assert report["counts"]["videos_ok"] == 0
    assert report["counts"]["videos_unverified"] >= 1
    # 未验证时应触发补下
    assert any(work_id == POST_OK for work_id, _ in fallback.urls)
    assert "container_only" in {item["reason"] for item in _failures(batch)}


def test_new_batch_does_not_delete_the_previous_one(tmp_path):
    raw = tmp_path / "raw"
    _write_raw(raw)
    out = tmp_path / "batches"
    index = out / "index.jsonl"
    out.mkdir()
    index.write_text('{"batch_id":"already-there"}\n', encoding="utf-8")
    first = create_batch_dir(out, "人工智能")
    marker = first / "keep.txt"
    marker.write_text("不要删", encoding="utf-8")
    assemble_batch(
        raw_dir=raw,
        batch_dir=first,
        keyword="人工智能",
        max_posts=5,
        max_comments_per_post=10,
        min_video_bytes=64,
        fallback=FakeFallback(),
        prober=_prober,
    )
    second = create_batch_dir(out, "人工智能")
    assemble_batch(
        raw_dir=raw,
        batch_dir=second,
        keyword="人工智能",
        max_posts=5,
        max_comments_per_post=10,
        min_video_bytes=64,
        fallback=FakeFallback(),
        prober=_prober,
    )
    assert marker.read_text(encoding="utf-8") == "不要删"
    assert (first / "posts.jsonl").is_file()
    assert (second / "posts.jsonl").is_file()
    lines = index.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["batch_id"] == "already-there"
    assert len(lines) == 3


def _failures(batch: Path) -> list[dict]:
    text = (batch / "failures.jsonl").read_text(encoding="utf-8").strip()
    if not text:
        return []
    return [json.loads(line) for line in text.splitlines()]
