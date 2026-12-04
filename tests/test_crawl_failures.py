import json
from pathlib import Path

from douyin_crawl.batch import read_json, read_jsonl, write_json, write_jsonl
from douyin_crawl.crawl_failures import apply_crawl_log_failures, parse_crawl_log
from douyin_crawl.merge_comments import merge_sub_comments_into_batch


SAMPLE_LOG = """
2026-12-03 22:04:22 asyncio ERROR (base_events.py:1785) - Task exception was never retrieved
future: <Task finished name='7617124416941608230' coro=<DouYinCrawler.get_comments() done, defined at D:\\work\\douyin-crawl\\external\\MediaCrawler\\media_platform\\douyin\\core.py:253> exception=ConnectError('All connection attempts failed')>
httpcore.ConnectError: All connection attempts failed
    sub_comments_res = await self.get_sub_comments(aweme_id, comment_id, sub_comments_cursor)
  File "D:\\work\\douyin-crawl\\src\\douyin_crawl\\drivers\\guards.py", line 93, in get_sub_comments
  File "D:\\work\\douyin-crawl\\external\\MediaCrawler\\media_platform\\douyin\\client.py", line 276, in get_sub_comments
httpx.ConnectError: All connection attempts failed
"""

STRUCTURED_LOG = (
    "[douyin-crawl] COMMENT_FETCH_FAILED work_id=7617124416941608230 "
    "reason=connect_error exc_type=ConnectError detail=All connection attempts failed\n"
)


def test_parse_unretrieved_connect_error():
    rows = parse_crawl_log(SAMPLE_LOG)
    assert len(rows) == 1
    assert rows[0]["work_id"] == "7617124416941608230"
    assert rows[0]["reason"] == "connect_error"
    assert rows[0]["stage"] == "sub_comments"
    assert "ConnectError" in rows[0]["detail"]
    assert "never retrieved" in rows[0]["detail"] or "未等待" in rows[0]["detail"]


def test_parse_structured_failure_and_dedupe_same_reason():
    rows = parse_crawl_log(SAMPLE_LOG + "\n" + STRUCTURED_LOG)
    # 同一作品、同一 reason 在 apply 时会去重；解析阶段允许两条不同 detail
    assert any(row["reason"] == "connect_error" for row in rows)
    applied = parse_crawl_log(STRUCTURED_LOG)
    assert applied[0]["work_id"] == "7617124416941608230"
    assert applied[0]["reason"] == "connect_error"
    assert "ConnectError" in applied[0]["detail"]


def test_apply_crawl_log_failures_updates_report(tmp_path: Path):
    batch = tmp_path / "batch"
    (batch / "logs").mkdir(parents=True)
    (batch / "logs" / "mediacrawler.log").write_text(SAMPLE_LOG, encoding="utf-8")
    write_jsonl(
        batch / "failures.jsonl",
        [
            {
                "work_id": "1",
                "stage": "search",
                "tool": "pipeline",
                "reason": "truncated_by_limit",
                "detail": "上限",
            }
        ],
    )
    write_json(
        batch / "report.json",
        {"counts": {"posts": 3, "comments": 44, "failures": 1}, "alignment": {}},
    )
    (batch / "posts.jsonl").write_text('{"work_id":"keep"}\n', encoding="utf-8")
    added = apply_crawl_log_failures(batch)
    assert len(added) == 1
    failures = read_jsonl(batch / "failures.jsonl")
    assert len(failures) == 2
    assert failures[1]["work_id"] == "7617124416941608230"
    report = read_json(batch / "report.json")
    assert report["counts"]["failures"] == 2
    assert (batch / "posts.jsonl").read_text(encoding="utf-8") == '{"work_id":"keep"}\n'
    # 再跑一遍不会重复记账
    assert apply_crawl_log_failures(batch) == []
    assert len(read_jsonl(batch / "failures.jsonl")) == 2


def _seed_batch(tmp_path: Path) -> Path:
    batch = tmp_path / "merge-batch"
    batch.mkdir()
    write_jsonl(
        batch / "comments.jsonl",
        [
            {
                "schema_version": 1,
                "work_id": "7617124416941608230",
                "aweme_id": "7617124416941608230",
                "comment_id": "c1",
                "text": "一级甲",
                "parent_comment_id": "0",
                "level": 1,
            },
            {
                "schema_version": 1,
                "work_id": "7606283396171451648",
                "aweme_id": "7606283396171451648",
                "comment_id": "o1",
                "text": "其他作品一级",
                "parent_comment_id": "0",
                "level": 1,
            },
            {
                "schema_version": 1,
                "work_id": "7606283396171451648",
                "aweme_id": "7606283396171451648",
                "comment_id": "o2",
                "text": "其他作品楼中楼",
                "parent_comment_id": "o1",
                "level": 2,
            },
        ],
    )
    alignment = {
        "7617124416941608230": {
            "post": True,
            "comment_count": 1,
            "video_status": "ok",
            "video_path": "videos/7617124416941608230.mp4",
            "video_source": "mediacrawler",
        },
        "7606283396171451648": {
            "post": True,
            "comment_count": 2,
            "video_status": "ok",
            "video_path": "videos/7606283396171451648.mp4",
            "video_source": "mediacrawler",
        },
    }
    write_json(
        batch / "report.json",
        {
            "limits": {"max_sub_comments_per_post": 20},
            "counts": {
                "posts": 2,
                "comments": 3,
                "comments_level1": 2,
                "comments_sub": 1,
                "failures": 0,
            },
            "alignment": alignment,
        },
    )
    write_json(batch / "alignment.json", alignment)
    (batch / "posts.jsonl").write_text('{"work_id":"7617124416941608230"}\n', encoding="utf-8")
    (batch / "videos").mkdir()
    (batch / "videos" / "7617124416941608230.mp4").write_bytes(b"video-bytes")
    return batch


def test_merge_sub_comments_dedupes_and_keeps_real_parent(tmp_path: Path):
    batch = _seed_batch(tmp_path)
    posts_before = (batch / "posts.jsonl").read_bytes()
    video_before = (batch / "videos" / "7617124416941608230.mp4").read_bytes()
    summary = merge_sub_comments_into_batch(
        batch,
        [
            {
                "comment_id": "s1",
                "aweme_id": "7617124416941608230",
                "content": "有效楼中楼",
                "parent_comment_id": "c1",
            },
            {
                "comment_id": "s1",
                "aweme_id": "7617124416941608230",
                "content": "重复",
                "parent_comment_id": "c1",
            },
            {
                "comment_id": "orphan",
                "aweme_id": "7617124416941608230",
                "content": "父评论不在本批",
                "parent_comment_id": "missing",
            },
            {
                "comment_id": "root-only",
                "aweme_id": "7617124416941608230",
                "content": "只有根评论字段，不能当父评论",
                "root_comment_id": "c1",
            },
            {
                "comment_id": "c1",
                "aweme_id": "7617124416941608230",
                "content": "已有一级，不应再写入",
                "parent_comment_id": "0",
            },
        ],
        "7617124416941608230",
        20,
    )
    assert summary["added"] == 1
    assert summary["skipped_dup"] >= 1
    assert summary["skipped_no_parent"] == 1
    comments = read_jsonl(batch / "comments.jsonl")
    assert [row["comment_id"] for row in comments if row["work_id"] == "7617124416941608230"] == [
        "c1",
        "s1",
    ]
    other = [row for row in comments if row["work_id"] == "7606283396171451648"]
    assert [row["comment_id"] for row in other] == ["o1", "o2"]
    added = next(row for row in comments if row["comment_id"] == "s1")
    assert added["parent_comment_id"] == "c1"
    assert added["level"] == 2
    report = read_json(batch / "report.json")
    assert report["counts"]["comments"] == 4
    assert report["counts"]["comments_level1"] == 2
    assert report["counts"]["comments_sub"] == 2
    alignment = read_json(batch / "alignment.json")
    assert alignment["7617124416941608230"]["comment_count"] == 2
    assert alignment["7617124416941608230"]["comment_count_level1"] == 1
    assert alignment["7617124416941608230"]["comment_count_sub"] == 1
    assert alignment["7606283396171451648"]["comment_count"] == 2
    assert (batch / "posts.jsonl").read_bytes() == posts_before
    assert (batch / "videos" / "7617124416941608230.mp4").read_bytes() == video_before


def test_merge_sub_comments_respects_cap(tmp_path: Path):
    batch = _seed_batch(tmp_path)
    items = [
        {
            "comment_id": f"s{i}",
            "aweme_id": "7617124416941608230",
            "content": f"回{i}",
            "parent_comment_id": "c1",
        }
        for i in range(5)
    ]
    summary = merge_sub_comments_into_batch(batch, items, "7617124416941608230", 2)
    assert summary["added"] == 2
    assert summary["skipped_cap"] == 3
    comments = read_jsonl(batch / "comments.jsonl")
    assert len([row for row in comments if row["work_id"] == "7617124416941608230" and row["level"] == 2]) == 2
