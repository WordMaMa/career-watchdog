import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from career_watchdog.delivery import deliver
from career_watchdog.normalize import Listing, normalize
from career_watchdog.service import months_back, published_range
from career_watchdog.settings import Profile
from career_watchdog.storage import Store

SCHEMA = Path(__file__).resolve().parents[1] / "career_watchdog" / "schema.sql"


def profile(store, name, accounts=(), active=True):
    return store.save_profile(
        Profile(name=name, statement=name), None, None, active, list(accounts)
    )["id"]


def insert(store, entries, scope=1):
    site = store.scope(scope)
    if not site["enabled"]:
        store.toggle(scope, None, True)
        site = store.scope(scope)
    batch = store.batch()
    run = store.begin_run(site, batch)
    records = []
    associations = {}
    for external_id, published, links in entries:
        records.append(
            normalize(
                site,
                Listing(
                    title="工程师",
                    published_at=published,
                    location="广州",
                    requirements="SQL",
                    url=f"https://{site['host']}/jobs/{external_id}",
                ),
                str(external_id),
            )
        )
        associations[str(external_id)] = links
    store.page(site, run, records, site["cursor"], site["cursor"], True, associations=associations)


def pushed_ids(store, account_id):
    rows = store.read(
        """SELECT m.body,i.job_id,j.external_id FROM messages m
        JOIN message_items i ON i.message_id=m.id JOIN jobs j ON j.id=i.job_id
        WHERE m.account_id=? ORDER BY m.id""",
        (account_id,),
    )
    return rows


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("today", {"1", "2"}),
        ("week", {"1", "2", "3"}),
        ("month", {"1", "2", "3", "4", "5"}),
        ("quarter", {"1", "2", "3", "4", "5", "6", "7"}),
        ("half_year", {"1", "2", "3", "4", "5", "6", "7", "8", "9"}),
    ],
)
def test_push_filters_by_published_range_and_recipients(service, period, expected):
    st = service.store
    st.save_account("wx", "主微信", True)
    st.save_account("other", "其他微信", True)
    pid = profile(st, "后端", ["wx"])
    other = profile(st, "设计", ["other"])
    st.toggle(1, None, None, 50)
    dates = {
        1: "2026-12-20",
        2: "2026-12-20T09:30:00",
        3: "2026-12-14",
        4: "2026-12-13",
        5: "2026-11-20",
        6: "2026-11-19",
        7: "2026-09-20",
        8: "2026-09-19",
        9: "2026-06-20",
        10: "2026-06-19",
        11: None,
    }
    entries = [(external_id, published, {pid: 80}) for external_id, published in dates.items()]
    entries.append((12, "2026-12-20", {other: 90}))
    insert(st, entries)
    result = service.push([pid], period, today=date(2026, 12, 20))
    rows = pushed_ids(st, "wx")
    found = set()
    for row in rows:
        assert row["body"].startswith("🔔 **推送 ")
        found.update(re.findall(r"/jobs/(\d+)", row["body"]))
    assert found == expected
    assert result["jobs"] == len(expected)
    assert result["accounts"] == 1
    assert result["messages"] == len(st.read("SELECT id FROM messages WHERE account_id='wx'"))
    assert result["skipped"] == []
    assert not pushed_ids(st, "other")
    assert all(row["external_id"] in expected for row in rows)


def test_push_skips_unavailable_recipients_and_rejects_empty_ranges(service):
    st = service.store
    st.save_account("wx", "主微信", True)
    st.save_account("paused", "停用微信", True)
    st.save_account("closed", "关闭微信", False)
    pid = profile(st, "后端", ["wx"])
    inactive = profile(st, "暂停", ["paused"], active=False)
    closed = profile(st, "关闭", ["closed"])
    insert(
        st,
        [
            (1, "2026-12-20", {pid: 80, inactive: 80, closed: 80}),
            (2, "2026-12-20", {pid: 80}),
        ],
    )
    st.write("UPDATE jobs SET stage='suppressed' WHERE external_id='2'")
    result = service.push([pid, inactive, closed], "today", today=date(2026, 12, 20))
    assert result == {
        "jobs": 1,
        "messages": 1,
        "accounts": 1,
        "skipped": ["暂停", "关闭"],
    }
    rows = pushed_ids(st, "wx")
    assert len(rows) == 1 and "/jobs/1" in rows[0]["body"]
    assert not pushed_ids(st, "paused") and not pushed_ids(st, "closed")
    with pytest.raises(ValueError, match="没有可推送的微信"):
        service.push([inactive], "today", today=date(2026, 12, 20))
    with pytest.raises(ValueError, match="没有可推送的微信"):
        service.push([closed], "today", today=date(2026, 12, 20))
    with pytest.raises(ValueError, match="画像不存在"):
        service.push(["missing"], "today", today=date(2026, 12, 20))
    with pytest.raises(ValueError, match="没有已采集发布时间"):
        service.push([pid], "today", today=date(2026, 12, 21))
    with pytest.raises(ValueError, match="请选择画像"):
        service.push([], "today", today=date(2026, 12, 20))
    with pytest.raises(ValueError, match="发布时间范围"):
        service.push([pid], "year", today=date(2026, 12, 20))


def test_push_can_repeat_and_respects_profile_state(service):
    st = service.store
    st.save_account("wx", "主微信", True)
    pid = profile(st, "后端", ["wx"])
    insert(st, [(1, "2026-12-20", {pid: 80})])
    first = service.push([pid], "today", today=date(2026, 12, 20))
    second = service.push([pid], "today", today=date(2026, 12, 20))
    assert first["messages"] == second["messages"] == 1
    bodies = [row["body"] for row in st.read("SELECT body FROM messages ORDER BY id")]
    assert len(bodies) == 2 and all("/jobs/1" in body for body in bodies)

    class Channel:
        ready = True

        def __init__(self):
            self.sent = []

        def send(self, body, client_id):
            self.sent.append((body, client_id))
            return "accepted", str(len(self.sent))

    channel = Channel()
    deliver(st, "wx", channel)
    deliver(st, "wx", channel)
    assert len(channel.sent) == 2
    assert len(st.read("SELECT 1 FROM messages WHERE status='accepted'")) == 2

    service.push([pid], "today", today=date(2026, 12, 20))
    st.activate([pid], False)
    assert st.claim("wx", True) is None
    assert st.read("SELECT status FROM messages ORDER BY id DESC LIMIT 1")[0]["status"] == (
        "cancelled"
    )


def test_published_range_month_ends():
    assert months_back(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert months_back(date(2026, 8, 31), 6) == date(2026, 2, 28)
    assert published_range("today", date(2026, 12, 20)) == (
        date(2026, 12, 20),
        date(2026, 12, 20),
    )
    assert published_range("week", date(2026, 1, 4)) == (
        date(2025, 12, 29),
        date(2026, 1, 4),
    )
    assert published_range("quarter", date(2026, 5, 15)) == (
        date(2026, 2, 15),
        date(2026, 5, 15),
    )
    with pytest.raises(ValueError):
        published_range("year", date(2026, 12, 20))


def test_upgrade_relaxes_message_items(tmp_path):
    schema = SCHEMA.read_text(encoding="utf8")
    current = """CREATE TABLE IF NOT EXISTS message_items(
    job_id INTEGER NOT NULL REFERENCES jobs, message_id INTEGER NOT NULL REFERENCES messages,
    part TEXT, account_id TEXT NOT NULL, PRIMARY KEY(message_id,job_id)
);"""
    legacy = schema.replace(current, current.replace("message_id,job_id", "job_id,account_id"))
    assert legacy != schema
    legacy = legacy.replace("PRAGMA user_version=6;", "PRAGMA user_version=5;")
    path = tmp_path / "data/jobs.sqlite3"
    path.parent.mkdir()
    with sqlite3.connect(path) as db:
        db.executescript(legacy)
        db.execute("INSERT INTO sites(site_key,company,host) VALUES('x','公司','example.org')")
        db.execute("INSERT INTO jobs(id,site_key,external_id,stage) VALUES(1,'x','1','ready')")
        db.execute(
            "INSERT INTO messages(id,account_id,status,body,created) VALUES(1,'wx','accepted','旧消息','2026-01-01T00:00:00+00:00')"
        )
        db.execute(
            "INSERT INTO messages(id,account_id,status,body,created) VALUES(2,'wx','pending','新消息','2026-01-02T00:00:00+00:00')"
        )
        db.execute("INSERT INTO message_items VALUES(1,1,'旧片段','wx')")
    store = Store(tmp_path)
    assert store.read("PRAGMA user_version")[0]["user_version"] == 6
    assert store.read("SELECT job_id,message_id,part,account_id FROM message_items") == [
        {"job_id": 1, "message_id": 1, "part": "旧片段", "account_id": "wx"}
    ]
    assert store.read(
        "SELECT name FROM sqlite_master WHERE type='view' AND name='eligible_messages'"
    )
    assert store.read("SELECT name FROM sqlite_master WHERE type='index' AND name='items_message'")
    with store.open(True) as db:
        db.execute("INSERT INTO message_items VALUES(1,2,'再次推送','wx')")
    assert len(store.read("SELECT 1 FROM message_items")) == 2
    with pytest.raises(sqlite3.IntegrityError), store.open(True) as db:
        db.execute("INSERT INTO message_items VALUES(1,2,'重复','wx')")
    assert store.read("PRAGMA foreign_key_check") == []
    assert Store(tmp_path).read("PRAGMA user_version")[0]["user_version"] == 6
