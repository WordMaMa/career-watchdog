import json
import secrets
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from career_watchdog import ai, builder
from career_watchdog.channel import WeChat
from career_watchdog.settings import ModelConfig
from career_watchdog.sources import Rules
from career_watchdog.web import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, False), base_url="http://127.0.0.1") as test:
        response = test.post(
            "/api/auth/setup",
            headers={"X-Login-Request": "1"},
            json={"username": "测试用户", "password": secrets.token_urlsafe(24)},
        )
        assert response.status_code == 200
        yield test


def test_api_boundary_and_profile(client):
    result = client.get("/api/status").json()
    assert len(result["sites"]) == 3
    assert client.get("/", headers={"host": "untrusted.test"}).status_code == 403
    assert client.post("/api/check").status_code == 403
    client.headers["x-career-watchdog-token"] = result["token"]
    assert client.post("/api/check", headers={"origin": "https://other.com"}).status_code == 403
    assert client.post("/api/check?scope=999").status_code == 400
    resp = client.post(
        "/api/profiles",
        json={"profile": {"name": "前端", "statement": "想在上海做前端"}, "activate": True},
    )
    assert resp.status_code == 200
    ref = resp.json()
    assert (
        client.post(
            "/api/profiles",
            json={"profile": {"name": "开发", "statement": "开发"}, "id": ref["id"], "version": 0},
        ).status_code
        == 400
    )
    client.post("/api/profiles/activate", json={"ids": [ref["id"]], "active": False})
    assert not client.get("/api/status").json()["profiles"][0]["active"]
    client.delete("/api/profiles/" + ref["id"])
    assert not client.get("/api/status").json()["profiles"]
    assert client.get("/docs").status_code == 404


def test_push_validation(client):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    profile = client.post(
        "/api/profiles", json={"profile": {"name": "研发", "statement": "后端"}, "activate": True}
    ).json()
    for body in (
        {"ids": [profile["id"]], "period": "year"},
        {"ids": [], "period": "today"},
        {"ids": [profile["id"]]},
    ):
        assert client.post("/api/profiles/push", json=body).status_code == 422
    assert (
        client.post("/api/profiles/push", json={"ids": ["missing"], "period": "today"}).status_code
        == 400
    )
    assert (
        client.post(
            "/api/profiles/push", json={"ids": [profile["id"]], "period": "today"}
        ).status_code
        == 400
    )


def test_minimal_profile_and_binding(client):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    for path in ("materials/preview", "profiles/draft", "jobs/1/preview-match"):
        assert client.post("/api/" + path).status_code in (404, 405)
    for invalid in (
        {"name": "研发"},
        {"name": "研发", "statement": " "},
        {"name": "研发", "statement": "后端", "roles": ["设计"]},
    ):
        assert client.post("/api/profiles", json={"profile": invalid}).status_code == 422

    service = client.app.state.service
    ids = ["first", "second"]
    for aid in ids:
        channel = WeChat(service.channel.folder / f"{aid}.json", aid, False)
        channel.account = {
            "confirmed": True,
            "context": "test",
            "user": aid,
            "token": secrets.token_urlsafe(24),
        }
        service.channel.channels[aid] = channel
        service.store.save_account(aid, aid, False)
    request = {"profile": {"name": "研发", "statement": "后端"}, "activate": True, "accounts": ids}
    ref = client.post("/api/profiles", json=request).json()
    assert client.post("/api/profiles", json=request).status_code == 400
    profiles = client.get("/api/status").json()["profiles"]
    assert len(profiles) == 1 and profiles[0]["body"] == request["profile"]
    assert set(profiles[0]["accounts"]) == set(ids)
    assert client.post("/api/profiles", json={**ref, **request, "accounts": [ids[1]]}).is_success
    accounts = client.get("/api/wechat/accounts").json()["accounts"]
    assert [a["profile_id"] for a in accounts] == [None, ref["id"]]
    assert client.delete("/api/profiles/" + ref["id"]).is_success
    assert all(
        a["profile_id"] is None for a in client.get("/api/wechat/accounts").json()["accounts"]
    )


def test_generated_versions_are_gated(service, monkeypatch, tmp_path):
    b = service.builder
    scope = b.add("公司", "https://example.org/list", "描述")

    @contextmanager
    def browser(*args):
        yield None

    monkeypatch.setattr(builder, "browser_page", browser)
    monkeypatch.setattr(builder, "sample", lambda p: "public")
    monkeypatch.setattr(
        builder,
        "ask",
        lambda *a: {"cards": ".item", "title": "h2", "link": "a", "requirements": "p"},
    )
    model = ModelConfig(enabled=True, name="test", purposes=["adapter"])
    key = service.store.scope(scope)["site_key"]

    def fail(*args):
        raise ValueError("样本缺失")

    monkeypatch.setattr(b, "verify", fail)
    with pytest.raises(ValueError):
        b.generate(scope, "描述", model)
    with pytest.raises(ValueError):
        b.activate(key, 1)
    monkeypatch.setattr(b, "verify", lambda *a: {"pages": 2})
    b.generate(scope, "描述", model)
    assert not service.store.scope(scope)["version"]
    b.activate(key, 2)
    assert service.store.scope(scope)["version"] == 2
    path = tmp_path / "adapters/generated" / key / "v002" / "rules.json"
    path.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError):
        b.activate(key, 2)
    with pytest.raises(ValueError):
        Rules(cards="a", title=".item", script="run")


def test_login_is_required_and_persistent(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREER_WATCHDOG_PUBLIC_HOST", "jobs.example.org")
    data = {"username": "测试账号", "password": secrets.token_urlsafe(20)}
    header = {"X-Login-Request": "1"}
    with TestClient(create_app(tmp_path, False), base_url="http://127.0.0.1") as browser:
        assert browser.get("/api/auth/state").json()["setup"]
        assert "求职雷达" not in browser.get("/").text
        for route in ("status", "jobs", "wechat/accounts", "sites", "check/progress"):
            assert browser.get("/api/" + route).status_code == 401
        assert browser.get("/static/index.html").status_code == 401
        assert browser.post("/api/auth/setup", json=data).status_code == 403
        assert browser.post("/api/auth/setup", headers=header, json=data).is_success
        stored = (tmp_path / "data/login.json").read_text()
        assert not any(x in stored for x in data.values())
        assert browser.post("/api/auth/setup", headers=header, json=data).status_code == 409
        token = browser.get("/api/status").json()["token"]
        assert browser.post(
            "/api/auth/logout", headers={"x-career-watchdog-token": token}
        ).is_success
        assert browser.get("/api/status").status_code == 401
    with TestClient(create_app(tmp_path, False), base_url="https://jobs.example.org") as browser:
        assert browser.get("/api/auth/state").status_code == 403
        browser.headers.update(
            {**header, "X-Forwarded-Proto": "https", "Origin": "https://jobs.example.org"}
        )
        assert not browser.get("/api/auth/state").json()["setup"]
        assert (
            browser.post("/api/auth/login", json={**data, "username": "其他用户"}).status_code
            == 401
        )
        success = browser.post("/api/auth/login", json=data)
        assert success.is_success
        assert (
            "HttpOnly" in success.headers["set-cookie"]
            and "Secure" in success.headers["set-cookie"]
        )
        assert browser.get("/api/status").is_success


def test_probe(client, monkeypatch):
    state = client.get("/api/status").json()
    client.headers["x-career-watchdog-token"] = state["token"]
    conf = state["settings"]
    conf["models"] = [{"name": "model", "enabled": True}]
    assert client.put("/api/settings", json=conf).is_success
    calls = []

    def reply(config, instruction, payload):
        calls.append(payload)
        return {"ok": True}

    monkeypatch.setattr(ai, "_complete", reply)
    assert client.post("/api/model/test").json()["ok"]
    assert client.get("/api/status").json()["probes"]["0"]["name"] == "model"
    assert calls == [{"message": "hello"}]
    conf["models"][0]["enabled"] = False
    client.put("/api/settings", json=conf)
    assert not client.get("/api/status").json()["probes"]
    assert not client.post("/api/model/test").json()["ok"]


def test_limits_and_activation(client):
    state = client.get("/api/status").json()
    client.headers["x-career-watchdog-token"] = state["token"]
    assert all(s["job_limit"] == 10 for s in state["sites"])
    for value in [0, -1, 501, 1.5, True]:
        assert client.patch("/api/scopes/1", json={"job_limit": value}).status_code == 422
    assert client.patch("/api/scopes/1", json={"job_limit": 8}).json()["job_limit"] == 8
    assert client.get("/api/sites").json()[1]["job_limit"] == 10
    a, b = [
        client.post(
            "/api/profiles", json={"profile": {"name": name, "statement": name}, "activate": True}
        ).json()
        for name in ["后端", "数据"]
    ]
    ids = [a["id"], b["id"]]
    url = "/api/profiles/activate"
    assert client.post(url, json={"ids": ids + ["不存在"], "active": False}).status_code == 400
    assert all(p["active"] for p in client.get("/api/status").json()["profiles"])
    assert client.post(url, json={"ids": ids, "active": False}).is_success
    assert not any(p["active"] for p in client.get("/api/status").json()["profiles"])
    assert client.post(url, json={"ids": ids}).is_success
    assert all(p["active"] for p in client.get("/api/status").json()["profiles"])
    assert client.post("/api/check?scope=1").status_code == 400
    for invalid in [0, -1, 101]:
        assert client.get(f"/api/scopes/1/jobs?limit={invalid}").status_code == 400


def test_model_list(client, monkeypatch, tmp_path):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    one = {"name": "a", "enabled": True, "base_url": "https://one.example.org/v1"}
    two = dict(one, name="b", base_url="https://two.example.org/v1")
    response = client.put("/api/models", json={"models": [one, two]})
    assert response.is_success
    assert client.put("/api/models", json={"models": [two, one]}).is_success
    attempts = []

    def reply(model, instruction, payload):
        attempts.append(model.name)
        if model.name == "b":
            raise ValueError("模拟超时")
        return {"ok": True}

    monkeypatch.setattr(ai, "_complete", reply)
    assert client.post("/api/model/test").json()["index"] == 1
    assert attempts == ["b", "a"]
    assert client.post("/api/model/test?index=0").json()["ok"] is False
    assert client.put("/api/models", json={"models": [one, one]}).status_code == 422
    assert (
        client.put("/api/models", json={"models": [dict(one, api_key_env="PATH")]}).status_code
        == 422
    )
    config = tmp_path / "config/local.json"
    assert json.loads(config.read_text(encoding="utf8"))["models"][0]["name"] == "b"
    config.write_text("{", encoding="utf8")
    assert client.post("/api/settings/reload").status_code == 400
    assert len(client.get("/api/models").json()["models"]) == 2
    config.write_text(json.dumps({"models": [one]}), encoding="utf8")
    assert client.post("/api/settings/reload").is_success


def test_model_keys_are_write_only(client, tmp_path):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    key = secrets.token_urlsafe(24)
    config = tmp_path / "config/local.json"
    a = {"name": "主", "base_url": "https://a.example.org/v1", "api_key": key}
    result = client.put("/api/models", json={"models": [a, {"name": "备"}]})
    assert result.is_success and key not in result.text
    assert key not in client.get("/api/status").text
    models = client.get("/api/models").json()["models"]
    assert "api_key" not in models[0] and models[0]["key_ref"]
    assert client.put("/api/models", json={"models": models[::-1]}).is_success
    state = client.get("/api/status").json()["settings"]
    assert client.put("/api/settings", json=state).is_success
    assert json.loads(config.read_bytes())["models"][1]["api_key"] == key
    assert not client.put(
        "/api/models", json={"models": [dict(models[0], base_url="https://other.example.org")]}
    ).is_success
    assert client.put("/api/models", json={"models": [dict(models[0], api_key="")]}).is_success
    assert key not in config.read_text(encoding="utf8")


def test_wechat_unbind_and_delete_bound_account(client):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    service = client.app.state.service
    for aid in ("first", "second"):
        account = WeChat(service.channel.folder / f"{aid}.json", aid, True)
        account.account = {
            "confirmed": True,
            "context": "test",
            "user": aid,
            "token": secrets.token_urlsafe(24),
        }
        service.channel.channels[aid] = account
        service.store.save_account(aid, aid, True)
    request = {
        "profile": {"name": "研发", "statement": "后端"},
        "activate": True,
        "accounts": ["first", "second"],
    }
    ref = client.post("/api/profiles", json=request).json()
    assert client.post("/api/wechat/accounts/first/unbind").is_success
    accounts = {a["id"]: a for a in client.get("/api/wechat/accounts").json()["accounts"]}
    assert accounts["first"]["profile_id"] is None
    assert accounts["second"]["profile_id"] == ref["id"]
    assert client.post("/api/wechat/accounts/missing/unbind").status_code == 400
    assert client.delete("/api/wechat/accounts/second").is_success
    accounts = {a["id"]: a for a in client.get("/api/wechat/accounts").json()["accounts"]}
    assert list(accounts) == ["first"]
    assert client.get("/api/status").json()["profiles"][0]["accounts"] == []
    assert client.delete("/api/wechat/accounts/first").is_success
    assert not client.get("/api/wechat/accounts").json()["accounts"]
