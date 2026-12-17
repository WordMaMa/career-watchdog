"""使用离线列表验证候选排序、数量上限和终止边界。"""

import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from career_watchdog import selection
from career_watchdog import service as runner
from career_watchdog.matching import Profile


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_scoped_cancellation_and_restart(service, monkeypatch):
    gate = threading.Event()

    @contextmanager
    def paused(site, alive):
        while not gate.wait(0.01):
            if not alive():
                raise ValueError("已停止")
        yield None

    monkeypatch.setattr(runner, "browser_page", paused)
    service.store.toggle(3, True, None)
    ids = service.check(manual=True)
    assert len(ids) == 2
    wait_for(lambda: all(s["status"] == "running" for s in service.store.sites()[:2]))
    assert service.cancel(1) == 1
    wait_for(lambda: 1 not in service.progress())
    assert list(service.progress()) == [2]
    assert service.cancel() == 1
    wait_for(lambda: not service.progress())
    assert all(service.tasks[k]["status"] == "cancelled" for k in ids)
    assert not service.store.jobs()
    assert service.store.scope(1)["status"] == "cancelled"
    service.check(1, manual=True)
    assert service.cancel(1) == 1
    wait_for(lambda: not service.progress())


@pytest.mark.parametrize("use_profiles,expected", [(False, {"3", "4"}), (True, {"1", "2"})])
def test_limit_and_union(service, monkeypatch, use_profiles, expected):
    site = service.store.scope(1)
    service.store.toggle(1, None, None, 2)
    if use_profiles:
        for role in ["后端开发", "设计"]:
            service.store.save_profile(Profile(name=role, roles=[role]), None, None, True)
    items = [
        {"title": title, "url": "/job?postId=" + str(i), "updated_at": f"2026-01-0{i}"}
        for i, title in enumerate(["后台开发", "平面设计", "营销", "销售"], 1)
    ]
    opened = []

    @contextmanager
    def browser(site, alive):
        yield SimpleNamespace(url=site["url"])

    monkeypatch.setattr(runner, "browser_page", browser)
    monkeypatch.setattr(selection, "page_info", lambda *args: ("first", 1, False))
    monkeypatch.setattr(selection, "summaries", lambda *args: items)
    monkeypatch.setattr(
        selection, "detail_record", lambda page, site, rules, item: opened.append(item.title)
    )
    for _ in range(2):
        task = service.check(site["id"], manual=True)[0]
        wait_for(lambda: not service.progress())
        assert service.tasks[task]["status"] == "complete", service.tasks[task]["message"]
        assert {j["external_id"] for j in service.store.jobs()} == expected
    assert len(opened) == 2
    assert service.store.scope(1)["limited"]
    assert not service.store.scope(1)["enabled"]


def test_summary_window_and_partial_coverage(service, monkeypatch):
    st = service.store
    st.toggle(1, None, None, 1)
    st.save_profile(Profile(name="研发", roles=["研发"]), None, None, True)
    visits = []

    @contextmanager
    def browser(site, alive):
        yield SimpleNamespace(url=site["url"], index=0)

    def advance(page, *args):
        page.index += 1

    def sample(page, rules):
        visits.append(page.index)
        return [
            {"title": "研发" if page.index == 2 else "运营", "url": f"/job?postId={page.index}"}
        ]

    monkeypatch.setattr(runner, "browser_page", browser)
    monkeypatch.setattr(selection, "page_info", lambda p, *a: (str(p.index), 200, True))
    monkeypatch.setattr(selection, "advance", advance)
    monkeypatch.setattr(selection, "summaries", sample)
    monkeypatch.setattr(selection, "detail_record", lambda *a: None)
    service.check(1, manual=True)
    wait_for(lambda: not service.progress())
    assert visits == [0, 1, 2] and st.jobs()[0]["external_id"] == "2"
    monkeypatch.setattr(
        selection, "summaries", lambda *args: [{"title": "设计", "url": "/job?postId=9"}]
    )
    monkeypatch.setattr(selection, "page_info", lambda *args: ("first", 200, True))
    st.activate(st.profiles()[0]["id"], 1, False)
    for _ in range(2):
        service.check(1, manual=True)
        wait_for(lambda: not service.progress())
    assert len(st.jobs()) == 2
    assert all(job["visible"] for job in st.jobs())
