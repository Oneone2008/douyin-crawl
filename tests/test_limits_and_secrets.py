import json
from pathlib import Path

import pytest

from douyin_crawl.limits import (
    TRIAL_DEFAULT_POSTS,
    TRIAL_DEFAULT_SUB_COMMENTS,
    TRIAL_MAX_POSTS,
    TRIAL_MAX_SUB_COMMENTS,
    CrawlSpec,
    LimitError,
    enforce_limits,
)
from douyin_crawl.secrets import cookie_status, load_dotenv, redact


def _spec(**kwargs) -> CrawlSpec:
    data = dict(
        keyword="人工智能",
        max_posts=TRIAL_DEFAULT_POSTS,
        max_comments_per_post=10,
        login="qrcode",
        headless=False,
        mediacrawler_home="external/MediaCrawler",
        out_root="data/batches",
        mode="trial",
        sub_comments=True,
        max_sub_comments_per_post=TRIAL_DEFAULT_SUB_COMMENTS,
    )
    data.update(kwargs)
    return CrawlSpec(**data)


def test_trial_defaults_stay_small():
    spec = enforce_limits(_spec())
    assert spec.max_posts == 3
    assert spec.max_posts <= TRIAL_MAX_POSTS
    assert spec.sub_comments is True
    assert spec.max_sub_comments_per_post == TRIAL_DEFAULT_SUB_COMMENTS


def test_trial_rejects_many_posts_and_keywords(monkeypatch):
    monkeypatch.setenv("DOUYIN_CRAWL_CONFIRM_LARGE_CRAWL", "yes")
    with pytest.raises(LimitError):
        enforce_limits(_spec(max_posts=6))
    with pytest.raises(LimitError):
        enforce_limits(_spec(keyword="人工智能,数学"))


def test_trial_allows_subcomments_within_cap():
    spec = enforce_limits(_spec(sub_comments=True, max_sub_comments_per_post=TRIAL_MAX_SUB_COMMENTS))
    assert spec.sub_comments is True
    assert spec.max_sub_comments_per_post == TRIAL_MAX_SUB_COMMENTS


def test_trial_rejects_too_many_subcomments():
    with pytest.raises(LimitError):
        enforce_limits(_spec(sub_comments=True, max_sub_comments_per_post=TRIAL_MAX_SUB_COMMENTS + 1))


def test_trial_can_turn_off_subcomments():
    spec = enforce_limits(_spec(sub_comments=False, max_sub_comments_per_post=20))
    assert spec.sub_comments is False
    assert spec.max_sub_comments_per_post == 0


def test_collect_without_confirm_stays_at_trial_scale():
    with pytest.raises(LimitError):
        enforce_limits(_spec(mode="collect", max_posts=6))


def test_collect_confirm_still_has_a_ceiling(monkeypatch):
    monkeypatch.setenv("DOUYIN_CRAWL_CONFIRM_LARGE_CRAWL", "yes")
    enforce_limits(_spec(mode="collect", max_posts=30, keyword="人工智能,数学"))
    with pytest.raises(LimitError):
        enforce_limits(_spec(mode="collect", max_posts=31))


def test_legacy_confirm_name_still_unlocks_collect(monkeypatch):
    """仓库外旧脚本若仍设置旧变量名，正式采集确认应继续生效。"""

    from douyin_crawl.envnames import CONFIRM_LARGE_CRAWL, legacy_name

    old = legacy_name(CONFIRM_LARGE_CRAWL)
    assert old == "".join(chr(code) for code in (77, 75, 67)) + "_CONFIRM_LARGE_CRAWL"
    monkeypatch.delenv(CONFIRM_LARGE_CRAWL, raising=False)
    monkeypatch.setenv(old, "yes")
    enforce_limits(_spec(mode="collect", max_posts=30, keyword="人工智能,数学"))


def test_new_confirm_name_wins_over_legacy(monkeypatch):
    from douyin_crawl.envnames import CONFIRM_LARGE_CRAWL, legacy_name

    monkeypatch.setenv(legacy_name(CONFIRM_LARGE_CRAWL), "yes")
    monkeypatch.setenv(CONFIRM_LARGE_CRAWL, "no")
    with pytest.raises(LimitError):
        enforce_limits(_spec(mode="collect", max_posts=6))


def test_redact_and_dotenv(tmp_path, monkeypatch):
    secret = "sessionid=SHOULD_NOT_LEAK"
    assert redact(f"header {secret} tail", [secret]) == "header [已省略] tail"
    env_file = tmp_path / ".env"
    env_file.write_text(f"DY_COOKIES={secret}\n# comment\n\n", encoding="utf-8")
    monkeypatch.delenv("DY_COOKIES", raising=False)
    load_dotenv(env_file)
    assert cookie_status() == "已设置"
    monkeypatch.delenv("DY_COOKIES", raising=False)


def test_example_configs_are_small():
    root = Path(__file__).resolve().parents[1]
    for name in ("trial.example.json", "collect.example.json"):
        data = json.loads((root / "config" / name).read_text(encoding="utf-8"))
        assert data["max_posts"] <= 5
        assert data["sub_comments"] is True
        assert data.get("max_sub_comments_per_post", 20) <= 50
        assert "," not in data["keyword"] and "，" not in data["keyword"]
