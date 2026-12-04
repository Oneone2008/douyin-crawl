import asyncio

from douyin_crawl.drivers.guards import attach_aweme_quota, attach_sub_comment_cap, allowed_aweme_ids
from douyin_crawl.parse_raw import comment_level, is_first_level, parent_comment_id_of


class DummyCrawler:
    def __init__(self):
        self.downloaded = []
        self.commented = []

    async def download_media(self, aweme_item):
        self.downloaded.append(aweme_item["aweme_id"])
        return f"dl-{aweme_item['aweme_id']}"

    async def batch_get_note_comments(self, aweme_list):
        self.commented.extend(list(aweme_list))
        return list(aweme_list)


class DummyClient:
    def __init__(self):
        self.calls = []

    async def get_sub_comments(self, aweme_id, comment_id, cursor=0):
        self.calls.append((aweme_id, comment_id, cursor))
        return {
            "has_more": 1,
            "cursor": cursor + 2,
            "comments": [{"cid": f"{comment_id}-a"}, {"cid": f"{comment_id}-b"}],
        }


def test_allowed_aweme_ids_keeps_first_n():
    tracker = {}
    assert [allowed_aweme_ids(tracker, f"id{i}", 3) for i in range(1, 6)] == [
        True,
        True,
        True,
        False,
        False,
    ]
    assert allowed_aweme_ids(tracker, "id2", 3) is True


def test_aweme_quota_skips_media_and_comments_beyond_max():
    ok, message = attach_aweme_quota(DummyCrawler, 3)
    assert ok, message
    crawler = DummyCrawler()
    ids = [f"aweme{i}" for i in range(1, 11)]

    async def run():
        for aweme_id in ids:
            await crawler.download_media({"aweme_id": aweme_id})
        await crawler.batch_get_note_comments(ids)

    asyncio.run(run())
    assert crawler.downloaded == ["aweme1", "aweme2", "aweme3"]
    assert crawler.commented == ["aweme1", "aweme2", "aweme3"]


def test_sub_comment_cap_stops_after_limit():
    ok, message = attach_sub_comment_cap(DummyClient, 3)
    assert ok, message
    client = DummyClient()

    async def run():
        first = await client.get_sub_comments("post1", "c1", 0)
        second = await client.get_sub_comments("post1", "c2", 0)
        third = await client.get_sub_comments("post1", "c3", 0)
        return first, second, third

    first, second, third = asyncio.run(run())
    assert len(first["comments"]) == 2
    assert first["has_more"] == 1
    assert len(second["comments"]) == 1
    assert second["has_more"] == 0
    assert third["comments"] == []
    assert third["has_more"] == 0


def test_parent_comment_id_ignores_root_fallback():
    item = {
        "comment_id": "c3",
        "reply_id": "c2",
        "root_comment_id": "c1",
        "parent_comment_id": "c2",
    }
    assert parent_comment_id_of(item) == "c2"
    only_root = {"comment_id": "c3", "root_comment_id": "c1"}
    assert parent_comment_id_of(only_root) == "0"
    assert is_first_level({"comment_id": "c1", "parent_comment_id": "0"})
    assert not is_first_level(item)
    by_id = {
        "c1": {"comment_id": "c1", "parent_comment_id": "0"},
        "c2": {"comment_id": "c2", "parent_comment_id": "c1"},
        "c3": item,
    }
    assert comment_level(by_id["c1"], by_id) == 1
    assert comment_level(by_id["c2"], by_id) == 2
    assert comment_level(item, by_id) == 3


def test_sub_comment_fetch_error_is_logged_and_does_not_raise():
    class Boom(Exception):
        pass

    class FlakyClient:
        def __init__(self):
            self.calls = 0

        async def get_sub_comments(self, aweme_id, comment_id, cursor=0):
            self.calls += 1
            raise Boom("All connection attempts failed")

    ok, message = attach_sub_comment_cap(FlakyClient, 20)
    assert ok, message
    client = FlakyClient()

    async def run():
        return await client.get_sub_comments("7617124416941608230", "c1", 0)

    result = asyncio.run(run())
    assert result["comments"] == []
    assert result["has_more"] == 0
    assert client.calls == 1
    failures = getattr(client, "_douyin_comment_failures", [])
    assert len(failures) == 1
    assert failures[0]["work_id"] == "7617124416941608230"
    assert failures[0]["reason"] == "connect_error"


def test_get_comments_guard_swallows_connect_error():
    class Boom(Exception):
        pass

    class FlakyCrawler:
        async def get_comments(self, aweme_id, semaphore):
            raise Boom("All connection attempts failed")

    from douyin_crawl.drivers.guards import attach_comment_error_guard

    ok, message = attach_comment_error_guard(FlakyCrawler)
    assert ok, message
    crawler = FlakyCrawler()

    async def run():
        return await crawler.get_comments("7617124416941608230", None)

    assert asyncio.run(run()) is None
    failures = getattr(crawler, "_douyin_comment_failures", [])
    assert failures[0]["reason"] == "connect_error"
    assert failures[0]["work_id"] == "7617124416941608230"
