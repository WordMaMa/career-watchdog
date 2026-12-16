import json

import pytest

from career_watchdog.delivery import deliver
from career_watchdog.matching import Profile
from career_watchdog.normalize import Listing, normalize
from career_watchdog.storage import Store


def insert(store, scope, ids, batch=None, final=True, title="工程师"):
    site = store.scope(scope)
    if not site["enabled"]:
        store.toggle(scope, None, True)
        site = store.scope(scope)
    run = store.begin_run(site, batch or store.batch())
    records = [
        normalize(
            site,
            Listing(
                title=title,
                location="广州",
                requirements="SQL",
                url=f"https://{site['host']}/jobs/{i}",
            ),
            str(i),
        )
        for i in ids
    ]
    store.page(site, run, records, site["cursor"], site["cursor"] if final else None, final)
    return run


def test_silent_baseline_and_durable_dedupe(service, tmp_path):
    st = service.store
    insert(st, 1, [1, 2], final=False)
    assert st.scope(1)["cursor"] == 2
    st = Store(tmp_path)
    assert st.scope(1)["status"] == "partial"
    insert(st, 1, [2, 3])
    service.process()
    assert st.stats()["jobs"] == 3
    assert st.stats()["pending"] == 0
    insert(st, 1, list(range(1, 15)))
    service.process()
    rows = st.read("SELECT * FROM messages")
    assert len(rows) == 3
    assert [r["body"].count("https://") for r in rows] == [5, 5, 1]
    insert(st, 1, [4, 5, 6], title="变更标题")
    service.process()
    assert len(st.read("SELECT * FROM message_items")) == 11
    assert st.stats()["jobs"] == 14
    assert len(st.read("SELECT * FROM job_versions")) == 17
    assert st.read("PRAGMA foreign_key_check") == []


def test_profile_snapshot_and_erasure(service):
    st = service.store
    insert(st, 1, [1])
    a = st.save_profile(Profile(name="广州", locations=["广州"]), None, None, True)
    batch = st.batch()
    b = st.save_profile(Profile(name="上海", locations=["上海"]), None, None, True)
    insert(st, 1, [2], batch)
    service.process()
    assert st.jobs()[0]["result"]["score"] == 100
    assert st.jobs()[0]["result"]["profile"] == "广州"
    insert(st, 1, [3])
    service.process()
    assert st.jobs()[0]["result"]["score"] == 0
    st.erase(a["id"])
    assert st.profiles()[0]["id"] == b["id"]
    assert st.read("SELECT body FROM messages WHERE status='cancelled'") == [{"body": ""}]
    assert len(st.read("SELECT * FROM message_items")) == 2
    assert st.read("PRAGMA integrity_check") == [{"integrity_check": "ok"}]


def test_block_cancels_old_work_and_rebuilds_digest(service):
    st = service.store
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
    row = st.claim(True)
    assert row["body"].count("https://") == 2
    assert "字节" not in row["body"]
    assert len(st.jobs()) == 3
    st.toggle(2, False, None)
    assert not st.scope(2)["baseline"]
    with pytest.raises(ValueError):
        st.page(site, run, [], 2, 2, True)
    insert(st, 2, [1, 2, 3])
    service.process()
    assert st.claim(True) is None


def test_delivery_ambiguous_and_recovery(service, tmp_path):
    st = service.store
    insert(st, 1, [1])
    insert(st, 1, [2])
    service.process()

    class Channel:
        ready = False

        def send(self, body, client_id):
            raise TimeoutError

    ch = Channel()
    deliver(st, ch)
    assert st.jobs()[0]["notification"] == "blocked"
    ch.ready = True
    deliver(st, ch)
    assert st.jobs()[0]["notification"] == "unknown"
    assert st.claim(True) is None
    insert(st, 1, [3])
    service.process()
    assert st.claim(True)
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
