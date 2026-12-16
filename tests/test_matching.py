import pytest

from career_watchdog.matching import Profile, evaluate
from career_watchdog.normalize import Listing, experience, normalize, salary
from career_watchdog.settings import Settings
from career_watchdog.sources import BUILTINS, detail_url, public_url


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


def test_six_dimensions():
    profile = Profile(
        name="甲",
        roles=["后端开发"],
        organizations=["腾讯/WXG"],
        locations=["深圳", "广州"],
        industries=["互联网"],
        max_required_months=24,
        min_monthly_cny=20000,
    )
    raw = sample()
    assert "track_id" not in raw["canonical_url"]
    assert raw["external_id"].startswith("000")
    result = evaluate(raw, profile, Settings())
    assert (result["score"], result["tier"]) == (90, "solo")
    assert evaluate(sample(salary="税前 20-30K/月·14薪"), profile, Settings())["score"] == 100
    conflict = sample(requirements="5 年以上工作经验")
    assert conflict["experience"]["state"] == "conflict"
    assert evaluate(conflict, profile, Settings(solo_min_score=60))["tier"] == "digest"


def test_unknown_and_hard_conditions():
    p = Profile(name="甲", locations=["广州"], required_dimensions=["location"])
    assert evaluate(sample(location="杭州"), p, Settings())["tier"] == "excluded"
    assert evaluate(sample(location=""), p, Settings())["tier"] == "digest"
    p.strict_unknown = True
    assert evaluate(sample(location=""), p, Settings())["tier"] == "excluded"
    assert evaluate(sample(), None, Settings())["score"] is None
    p = Profile(name="技能", skill_targets=["Python", "SQL"])
    assert evaluate(sample(), p, Settings())["score"] == 50
    p.exclude_keywords = ["开发"]
    assert evaluate(sample(), p, Settings())["tier"] == "excluded"


def test_ranges_and_identifiers():
    assert salary("面议")["state"] == "negotiable"
    assert experience(["两年以上工作经验", ""])["min_months"] == 24
    assert experience(["不限", ""])["state"] == "unlimited"
    assert experience(["", "3-5 年以上经验"])["max_months"] == 60
    with pytest.raises(ValueError):
        salary("税前30-10K/月")
    with pytest.raises(ValueError):
        Settings(digest_min_score=90, solo_min_score=40)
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
