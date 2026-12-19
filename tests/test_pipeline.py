import json
import sqlite3

import pytest

from career_watchdog.delivery import deliver
from career_watchdog.normalize import Listing, normalize
from career_watchdog.notification import render
from career_watchdog.settings import Profile
from career_watchdog.storage import Store


def profile(store, name, accounts=(), active=True):
    return store.save_profile(
        Profile(name=name, statement=name), None, None, active, list(accounts)
    )["id"]


def insert(store, scope, ids, batch=None, final=True, title="工程师", links=None, published=None):
    site = store.scope(scope)
    if not site["enabled"]:
        store.toggle(scope, None, True)
        site = store.scope(scope)
    batch = batch or store.batch()
    run = store.begin_run(site, batch)
    if links is None:
        links = {str(i): {pid: 80 for pid in store.targets(batch)} for i in ids}
    records = [
        normalize(
            site,
            Listing(
                title=title,
                published_at=published,
                location="广州",
                requirements="SQL",
                url=f"https://{site['host']}/jobs/{i}",
            ),
            str(i),
        )
        for i in ids
    ]
    store.page(
        site,
        run,
        records,
        site["cursor"],
        site["cursor"] if final else None,
        final,
        associations=links,
    )
    return run


def test_silent_baseline_and_durable_dedupe(service, tmp_path):
    st = service.store
    st.save_account("first", "模拟接收人甲", True)
    st.save_account("second", "模拟接收人乙", True)
    st.save_account("muted", "暂停接收", False)
    st.save_account("unbound", "未绑定", True)
    profile(st, "研发", ["first", "second", "muted"])
    insert(st, 1, [1, 2], final=False)
    assert st.scope(1)["cursor"] == 2
    st = Store(tmp_path)
    assert st.scope(1)["status"] == "partial"
    insert(st, 1, [2, 3])
    service.process()
    assert st.stats()["jobs"] == 3
    assert st.stats()["pending"] == 0
    st.toggle(1, None, None, 20)
    insert(st, 1, list(range(1, 15)))
    service.process()
    rows = st.read("SELECT * FROM messages ORDER BY id")
    assert {row["account_id"] for row in rows} == {"first", "second"}
    assert len({row["client_id"] for row in rows}) == 6
    for recipient in ("first", "second"):
        copies = [row["body"] for row in rows if row["account_id"] == recipient]
        assert "**新增 5 个岗位**" in copies[0] and copies[0].count("\n---\n") == 4
        assert [body.count("https://") for body in copies] == [5, 5, 1]
    insert(st, 1, [4, 5, 6], title="变更标题")
    service.process()
    assert len(st.read("SELECT * FROM message_items")) == 11 * 2
    assert len(st.jobs()) == 14
    assert st.stats()["jobs"] == 14
    assert len(st.read("SELECT * FROM job_versions")) == 17
    assert st.read("PRAGMA foreign_key_check") == []


def test_profiles_and_routing(service):
    st = service.store
    for name in ["a", "b", "paused", "unbound"]:
        st.save_account(name, name, True)
    a = profile(st, "研发", ["a"])
    b = profile(st, "设计", ["b"])
    c = profile(st, "已停用", ["paused"], False)
    insert(st, 1, [1])
    insert(
        st,
        1,
        [2, 3, 4, 5],
        links={"2": {a: 96, b: 74, c: 100}, "3": {b: 60}, "4": {a: 0, c: 90}, "5": {a: 2}},
    )
    service.process()
    rows = st.read("SELECT * FROM messages ORDER BY account_id")
    assert [r["account_id"] for r in rows] == ["a", "b"]
    assert (
        "/jobs/2" in rows[0]["body"]
        and "/jobs/5" in rows[0]["body"]
        and "/jobs/3" not in rows[0]["body"]
    )
    assert (
        "/jobs/2" in rows[1]["body"]
        and "/jobs/3" in rows[1]["body"]
        and "/jobs/5" not in rows[1]["body"]
    )
    assert all("/jobs/4" not in row["body"] for row in rows)
    assert [p["id"] for p in st.jobs(job_id=2)[0]["profiles"]] == [c, a, b]
    st.activate([a], False)
    assert st.claim("a", True) is None
    st.activate([a], True)
    assert st.claim("a", True) is None
    st.erase(a)
    assert st.claim("b", True)["body"] == rows[1]["body"]
    assert {r["id"]: r["profile_id"] for r in st.accounts()}["a"] is None
    assert st.read("PRAGMA foreign_key_check") == []


def test_pending_reassignment_and_late_model(service):
    st = service.store
    st.save_account("wx", "甲", True)
    a = profile(st, "甲", ["wx"])
    insert(st, 1, [1])
    batch = st.batch()
    insert(st, 1, [2], batch)
    service.process()
    st.save_profile(Profile(name="新方向", statement="产品"), a, 1, True, [])
    b = profile(st, "乙", ["wx"])
    assert st.claim("wx", True) is None
    insert(st, 1, [3], batch, links={"3": {a: 100, b: 100}})
    service.process()
    assert not st.jobs(job_id=3)[0]["profiles"]
    assert st.claim("wx", True) is None
    insert(st, 1, [4])
    service.process()
    assert st.claim("wx", True)["profile_id"] == b


def test_block_cancels_old_work_and_rebuilds_digest(service):
    st = service.store
    st.save_account("offline", "模拟接收人", True)
    profile(st, "研发", ["offline"])
    for i in (1, 2):
        insert(st, i, [1])
    batch = st.batch()
    insert(st, 1, [2, 3], batch)
    insert(st, 2, [2], batch)
    service.process()
    assert len(st.read("SELECT * FROM messages")) == 1
    site = st.scope(2)
    run = st.begin_run(site, batch)
    st.toggle(2, True, None)
    assert not st.enabled(site)
    row = st.claim("offline", True)
    assert row["body"].count("https://") == 2
    assert "字节" not in row["body"]
    assert len(st.jobs()) == 3
    st.toggle(2, False, None)
    assert not st.scope(2)["baseline"]
    with pytest.raises(ValueError):
        st.page(site, run, [], 2, 2, True)
    insert(st, 2, [1, 2, 3])
    service.process()
    assert st.claim("offline", True) is None


def test_delivery_ambiguous_and_recovery(service, tmp_path):
    st = service.store
    st.save_account("offline", "模拟接收人", True)
    profile(st, "研发", ["offline"])
    insert(st, 1, [1])
    insert(st, 1, [2])
    service.process()

    class Channel:
        ready = False

        def send(self, body, client_id):
            raise TimeoutError

    ch = Channel()
    deliver(st, "offline", ch)
    assert st.jobs()[0]["notification"] == "blocked"
    ch.ready = True
    deliver(st, "offline", ch)
    assert st.jobs()[0]["notification"] == "unknown"
    assert st.claim("offline", True) is None
    insert(st, 1, [3])
    service.process()
    assert st.claim("offline", True)
    assert Store(tmp_path).jobs()[0]["notification"] == "unknown"


def test_disappearance_requires_two_complete_cycles(service):
    store = service.store
    insert(store, 1, [1, 2])
    insert(store, 1, [2], final=False)
    assert store.jobs()[-1]["visible"]
    insert(store, 1, [2])
    assert store.jobs()[-1]["visible"]
    insert(store, 1, [2])
    assert not store.jobs()[-1]["visible"]
    insert(store, 1, [1, 2])
    assert store.jobs()[-1]["visible"]
    assert (
        json.loads(store.read("SELECT payload FROM job_versions LIMIT 1")[0]["payload"])[
            "schema_version"
        ]
        == 1
    )


def test_many_profiles_and_paging(service):
    st = service.store
    st.toggle(1, None, None, 30)
    ids = [profile(st, name) for name in ("后端", "设计", "研发", "平台")]
    links = {str(i): {ids[0]: i, ids[1]: 60, ids[2]: 90, ids[3]: 50} for i in range(1, 26)}
    insert(st, 1, range(1, 26), links=links)
    selected = st.scoped_jobs(1, "", ids[0], 10, 10, False)
    assert selected["total"] == 25 and len(selected["jobs"]) == 10
    job = selected["jobs"][0]
    assert job["external_id"] == "15"
    assert [p["relevance"] for p in job["profiles"]] == [90, 60, 50, 15]
    assert not st.scoped_jobs(2, "", ids[1], 0, 5, False)["total"]
    insert(st, 1, [15], links={"15": {ids[1]: 98}})
    assert st.scoped_jobs(1, "", ids[0], 0, 20, False)["total"] == 24
    assert st.scoped_jobs(1, "", ids[1], 0, 20, False)["jobs"][0]["external_id"] == "25"
    assert st.read("PRAGMA foreign_key_check") == []


def test_upgrade_backup_and_reopen(tmp_path):
    path = tmp_path / "data/jobs.sqlite3"
    path.parent.mkdir()
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE profile_versions(id TEXT, version INTEGER, body TEXT, state TEXT);
            INSERT INTO profile_versions VALUES('a',1,'{"name":"旧"}','confirmed');
            INSERT INTO profile_versions VALUES('a',2,'{"name":"新","extra":"旧字段"}','confirmed');
            INSERT INTO profile_versions VALUES('b',1,NULL,'erased');
            CREATE TABLE wechat_accounts(id TEXT PRIMARY KEY,label TEXT,enabled INTEGER);
            INSERT INTO wechat_accounts VALUES('wx','账号',1);
            CREATE TABLE messages(id INTEGER PRIMARY KEY,account_id TEXT,status TEXT,body TEXT,next_attempt TEXT);
            INSERT INTO messages VALUES(1,'wx','pending','内容',NULL);
            CREATE TABLE jobs(id INTEGER PRIMARY KEY,stage TEXT);
            PRAGMA user_version=3;
        """)
    st = Store(tmp_path)
    assert st.profiles() == [
        {
            "id": "a",
            "active": 0,
            "version": 1,
            "accounts": [],
            "body": {"name": "新", "statement": ""},
        }
    ]
    assert st.accounts()[0]["profile_id"] is None
    assert st.read("SELECT status FROM messages")[0]["status"] == "cancelled"
    with pytest.raises(ValueError):
        st.activate(["a"])
    assert not st.targets(st.batch())
    st.save_profile(Profile(name="新", statement="产品"), "a", 1, True, ["wx"])
    assert Store(tmp_path).targets(st.batch()) == {"a": "产品"}
    backups = list(path.parent.glob("jobs-before-*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as original:
        assert original.execute("PRAGMA user_version").fetchone()[0] == 3
        assert original.execute("SELECT count(*) FROM profile_versions").fetchone()[0] == 3


def test_change_activation_before_save_does_not_drop_links(service):
    st = service.store
    st.save_account("wx", "测试", True)
    pid = profile(st, "后端", ["wx"])
    insert(st, 1, [1])
    batch = st.batch()
    st.activate([pid], False)
    insert(st, 1, [2], batch)
    service.process()
    assert st.jobs()[0]["profiles"][0]["id"] == pid
    assert not st.read("SELECT id FROM messages")
    st.activate([pid])
    service.process()
    assert st.claim("wx", True) is None


def test_increment_order_and_stability(service):
    st = service.store
    for scope in [1, 2, 3]:
        insert(st, scope, [1])
    batch = st.batch()
    insert(st, 3, [2, 3], batch)
    insert(st, 2, [2], batch)
    assert [s["id"] for s in st.sites()] == [3, 2, 1]
    insert(st, 3, [1, 2])
    insert(st, 1, [1])
    assert [s["id"] for s in st.sites()] == [3, 2, 1]
    insert(st, 1, [2])
    assert [s["id"] for s in st.sites()] == [1, 3, 2]


def test_remove_scoped_jobs(service):
    st = service.store
    st.save_account("wx", "接收", True)
    pid = profile(st, "产品", ["wx"])
    insert(st, 1, [1])
    insert(st, 1, [2], links={"2": {pid: 100}})
    insert(st, 1, [1, 3], links={"3": {pid: 1}})
    insert(st, 2, [4])
    assert st.scoped_jobs(1, "", pid, 0, 10, False)["jobs"][0]["external_id"] == "3"
    service.process()
    with pytest.raises(ValueError):
        st.remove_jobs(1, [2, 4])
    assert st.scope(1)["count"] == 3
    assert st.remove_jobs(1, [2, 1]) == 2
    assert st.remove_jobs(1, [2, 1]) == 0
    assert st.stats()["jobs"] == 2
    assert st.scope(1)["count"] == 1
    row = st.claim("wx", True)
    assert "/jobs/3" in row["body"] and "/jobs/2" not in row["body"]
    insert(st, 1, [1, 2, 3, 5])
    assert st.scope(1)["count"] == 2
    assert st.read("PRAGMA foreign_key_check") == []


def test_upgrade_limits_once(service):
    st = service.store
    assert all(site["job_limit"] == 10 for site in st.sites())
    st.toggle(1, None, None, 50)
    st.toggle(2, None, None, 13)
    with st.open(True) as db:
        db.execute("DROP TABLE removed_jobs")
        db.execute("PRAGMA user_version=4")
    upgraded = Store(service.root)
    assert upgraded.scope(1)["job_limit"] == 10
    assert upgraded.scope(2)["job_limit"] == 13
    assert not upgraded.removed(1)
    upgraded.toggle(1, None, None, 50)
    assert Store(service.root).scope(1)["job_limit"] == 50


def test_notification_preview():
    job = dict(
        company="示例公司",
        title="开发 [研发]",
        locations=[{"raw": "深圳"}],
        experience={"raw": ["三年以上"]},
        responsibilities="1.开发平台。",
        published_at="2026-02-10",
        updated_at="2026-03-11",
        canonical_url="https://example.org/jobs(1)?a=1&b=2",
    )
    preview = render({"payload": json.dumps(job)}, 400)
    assert r"[开发 \[研发\]](https://example.org/jobs%281%29?a=1&b=2)" in preview
    assert "**示例公司**" in preview and "2026" not in preview
    assert "📍 深圳 · **经验** 三年以上 · 发布于02月10日\n\n> 开发平台" in preview
    assert "JD" not in preview and "🗓" not in preview and preview.count("https://") == 1
    job.update(published_at=None, responsibilities="开发平台" * 200)
    plain = render({"payload": json.dumps(job)}, 200)
    assert "📍 深圳 · **经验** 三年以上\n\n> 开发平台" in plain
    assert "发布" not in plain and "2026-03-11" not in plain
    assert len(plain) <= 200 and "https://example.org/jobs%281%29?a=1&b=2" in plain


@pytest.mark.parametrize("scope", [1, 3])
def test_republish_after_backfill(service, scope):
    st = service.store
    st.save_account("wx", "接收", True)
    profile(st, "产品", ["wx"])
    insert(st, scope, [1])
    insert(st, scope, [1, 2], published="2026-01-01")
    service.process()
    assert st.scope(scope)["added"] == 1
    previous = st.claim("wx", True)
    assert previous
    st.write("UPDATE messages SET status='accepted' WHERE id=?", (previous["id"],))
    insert(st, scope, [1, 2], published=None)
    assert all(j["payload"]["published_at"] == "2026-01-01" for j in st.jobs())
    insert(st, scope, [1, 2], published="2026-01-02")
    assert st.scope(scope)["added"] == 2
    assert len(st.jobs()) == st.stats()["jobs"] == st.scope(scope)["count"] == 2
    assert {j["external_id"] for j in st.jobs()} == {"1", "2"}
    service.process()
    current = st.claim("wx", True)
    assert current and current["body"].count("发布于01月02日") == 2
    insert(st, scope, [1, 2], published="2026-01-02")
    service.process()
    assert st.scope(scope)["added"] == 0 and st.claim("wx", True) is None
    assert st.read("PRAGMA foreign_key_check") == []
    assert len(st.read("SELECT * FROM messages WHERE status='accepted'")) == 1


def test_byte_date_change_only_updates_metadata(service):
    st = service.store
    insert(st, 2, [1], published="2026-01-01")
    insert(st, 2, [1], published="2026-01-02")
    assert st.scope(2)["added"] == 0
    assert st.jobs()[0]["payload"]["published_at"] == "2026-01-02"
