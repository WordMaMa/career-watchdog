"""使用离线列表验证候选排序、数量上限和终止边界。"""

import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from career_watchdog import selection
from career_watchdog import service as runner
from career_watchdog.normalize import Listing
from career_watchdog.settings import ModelConfig, Profile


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
            service.store.save_profile(
                Profile(name=role, statement="寻找" + role), None, None, True
            )
        service.settings.models = [ModelConfig(name="测试", enabled=True)]
        profile = service.store.profiles()[0]
        service.store.activate([profile["id"]], False)
        service.store.save_profile(
            Profile(name="第二个方向", statement="寻找设计"), None, None, True
        )

        def respond(model, prompt, payload):
            assert payload["statements"] == ["寻找后端开发", "寻找设计"]
            assert all("url" not in row for row in payload["jobs"])
            return {
                "links": [
                    {"job": 1, "profile": 1, "relevance": 94},
                    {"job": 2, "profile": 2, "relevance": 74},
                    {"job": 3, "profile": 1, "relevance": 0},
                ],
                "more": False,
            }

        monkeypatch.setattr(runner.ai, "_complete", respond)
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
    if use_profiles:
        found = next(j for j in service.store.jobs() if j["external_id"] == "2")
        assert len(found["profiles"]) == 2
    assert len(opened) == 2
    assert service.store.scope(1)["limited"]
    assert not service.store.scope(1)["enabled"]


def test_summary_window_and_partial_coverage(service, monkeypatch):
    st = service.store
    st.toggle(1, None, None, 1)
    st.save_profile(Profile(name="研发", statement="研发"), None, None, True)
    service.settings.models = [ModelConfig(name="测试", enabled=True)]

    def respond(model, instruction, payload):
        links = [{"job": 1, "profile": 1, "relevance": 80}] if payload["page"] == 3 else []
        return {"links": links, "more": True}

    monkeypatch.setattr(runner.ai, "_complete", respond)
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
    st.erase(st.profiles()[0]["id"])
    for _ in range(2):
        service.check(1, manual=True)
        wait_for(lambda: not service.progress())
    assert len(st.jobs()) == 2
    assert all(job["visible"] for job in st.jobs())


def test_model_stop_and_failure(service, monkeypatch):
    st = service.store
    st.save_profile(Profile(name="产品", statement="产品经理"), None, None, True)
    service.settings.models = [ModelConfig(name="测试", enabled=True)]

    @contextmanager
    def browser(site, alive):
        yield SimpleNamespace(url=site["url"])

    monkeypatch.setattr(runner, "browser_page", browser)
    monkeypatch.setattr(selection, "page_info", lambda *a: ("first", 10, True))
    monkeypatch.setattr(
        selection, "summaries", lambda *a: [{"title": "设计", "url": "/job?postId=1"}]
    )
    monkeypatch.setattr(selection, "advance", lambda *a: pytest.fail("不应再翻页"))
    monkeypatch.setattr(runner.ai, "_complete", lambda *a: {"links": [], "more": False})
    task = service.check(1, manual=True)[0]
    wait_for(lambda: not service.progress())
    assert service.tasks[task]["status"] == "complete"
    assert not st.jobs()
    monkeypatch.setattr(
        runner.ai,
        "_complete",
        lambda *a: {"links": [{"job": 77, "profile": 1, "relevance": 90}], "more": True},
    )
    task = service.check(1, manual=True)[0]
    wait_for(lambda: not service.progress())
    assert service.tasks[task]["status"] == "failed" and not st.jobs()


@pytest.mark.parametrize("popup", [False, True])
def test_remove_stale_link_only_by_identity(service, monkeypatch, popup):
    st = service.store
    st.save_profile(Profile(name="研发", statement="Python"), None, None, True)
    service.settings.models = [ModelConfig(name="测试", enabled=True)]

    @contextmanager
    def browser(site, alive):
        yield SimpleNamespace(url=site["url"])

    def resolve(page, site, rules, i, row):
        return Listing(title=row["title"], url="https://careers.tencent.com/job?postId=42")

    monkeypatch.setattr(runner, "browser_page", browser)
    monkeypatch.setattr(selection, "page_info", lambda *a: ("first", 1, False))
    monkeypatch.setattr(
        selection,
        "summaries",
        lambda *a: [{"title": "研发", "url": "" if popup else "/job?postId=42"}],
    )
    monkeypatch.setattr(selection, "listing", resolve)
    monkeypatch.setattr(selection, "detail_record", lambda *a: None)
    for value in (80, 0):

        def reply(*args, number=value):
            return {"links": [{"job": 1, "profile": 1, "relevance": number}], "more": False}

        monkeypatch.setattr(runner.ai, "_complete", reply)
        task = service.check(1, manual=True)[0]
        wait_for(lambda: not service.progress())
        assert service.tasks[task]["status"] == "complete"
        assert len(st.jobs()) == 1 and bool(st.jobs()[0]["profiles"]) == bool(value)
