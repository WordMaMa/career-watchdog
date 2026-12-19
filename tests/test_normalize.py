import pytest

from career_watchdog.normalize import Listing, experience, normalize, salary
from career_watchdog.sources import BUILTINS, byte_dates, detail_url, jd_update, public_url


def test_alibaba_intermediate_detail_link():
    base = "https://talent.alibaba.com/off-campus/position-list?positionDetailUrl="
    url = detail_url(
        base
        + "%2Foff-campus%2Fposition-detail%3FpositionId%3D100054880006%26track_id%3Dsample&lang=zh",
        "talent.alibaba.com",
    )
    assert BUILTINS["alibaba"][3].identity(url) == "100054880006"
    assert "lang=zh" in url
    with pytest.raises(ValueError):
        detail_url(
            base + "https://other.com/off-campus/position-detail?positionId=7", "talent.alibaba.com"
        )


def sample(**kw):
    source = {
        "site_key": "tencent",
        "company": "腾讯",
        "builtin": True,
        "host": "careers.tencent.com",
    }
    fields = dict(
        title="后台开发工程师",
        department="WXG",
        location="广州",
        experience="一年以上",
        requirements="熟悉 Python",
        url="https://careers.tencent.com/jobdesc.html?postId=000123456789012345678&track_id=old",
    )
    return normalize(source, Listing(**(fields | kw)), "000123456789012345678")


def test_normalization():
    raw = sample(published_at="2026-01-01")
    assert "track_id" not in raw["canonical_url"]
    assert raw["external_id"].startswith("000")
    assert raw["published_at"] == "2026-01-01"
    assert sample(requirements="5 年以上工作经验")["experience"]["state"] == "conflict"


def test_ranges_and_identifiers():
    assert salary("面议")["state"] == "negotiable"
    assert experience(["两年以上工作经验", ""])["min_months"] == 24
    assert experience(["不限", ""])["state"] == "unlimited"
    assert experience(["", "3-5 年以上经验"])["max_months"] == 60
    with pytest.raises(ValueError):
        salary("税前30-10K/月")
    assert (
        BUILTINS["bytedance"][3].identity(
            "https://jobs.bytedance.com/experienced/position/000123/detail"
        )
        == "000123"
    )
    assert (
        BUILTINS["alibaba"][3].identity("https://talent.alibaba.com/position-detail?positionId=001")
        == "001"
    )


@pytest.mark.parametrize(
    "target",
    [
        "http://example.com",
        "https://localhost",
        "https://127.0.0.1/path",
        "https://name:pwd@example.com",
        "file:///folder",
        "https://a.org:9000/",
        "https://a.org/?token=secret",
    ],
)
def test_public_scope(target):
    with pytest.raises(ValueError):
        public_url(target)


@pytest.mark.parametrize("stamp", ["更新于2026年2月3日", "更新于 2026-02-03"])
def test_update_stamp(stamp):
    assert jd_update(stamp + " 职位描述 推荐职位 更新于2025年1月2日") == "2026-02-03T00:00:00"
    assert jd_update("职位描述 更新于2025年1月2日") is None
    assert jd_update("更新于2026年2月30日") is None


def test_byte_publish_time():
    row = {"id": "000123", "publish_time": 1704038400000}
    other = {"id": "123", "publish_time": 1704038400}
    assert byte_dates({"data": {"job_post_detail": row, "recommend_job_post_List": [other]}}) == {
        "000123": "2024-01-01T00:00:00"
    }
    assert byte_dates({"data": {"job_post_list": [other, {"id": "456", "publish_time": 0}]}}) == {
        "123": "2024-01-01T00:00:00"
    }
    assert (
        byte_dates({"data": {"job_post_detail": {"id": "123", "create_time": 1704038400000}}}) == {}
    )
