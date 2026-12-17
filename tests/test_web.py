import io
import secrets
from contextlib import contextmanager

import pytest
from docx import Document
from fastapi.testclient import TestClient

from career_watchdog import ai, builder
from career_watchdog.materials import extract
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
        "/api/profiles", json={"profile": {"name": "前端", "locations": ["上海"]}, "activate": True}
    )
    assert resp.status_code == 200
    ref = resp.json()
    assert (
        client.post(
            "/api/profiles", json={"profile": {"name": "开发"}, "id": ref["id"], "version": 0}
        ).status_code
        == 400
    )
    client.post("/api/profiles/activate", json={**ref, "active": False})
    assert not client.get("/api/status").json()["profiles"][0]["active"]
    client.delete("/api/profiles/" + ref["id"])
    assert not client.get("/api/status").json()["profiles"]
    assert client.get("/docs").status_code == 404


def test_redaction_and_local_material(client):
    client.headers["x-career-watchdog-token"] = client.get("/api/status").json()["token"]
    body = "求职者 13812345678 a@example.com".encode()
    assert client.post("/api/materials/preview?ext=txt", content=body).status_code == 400
    res = client.post("/api/materials/preview?ext=txt&consent=true", content=body)
    assert res.json()["text"].count("[已遮盖]") == 2
    doc = Document()
    doc.add_paragraph("SQL")
    output = io.BytesIO()
    doc.save(output)
    assert "SQL" in extract(output.getvalue(), "docx")


def test_model_boundaries(monkeypatch):
    calls = []

    def reply(*args, **kwargs):
        calls.append(kwargs)

        class Result:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '{"profile":{"name":"后端","roles":["开发"]},"question":"意向城市？"}'
                            }
                        }
                    ]
                }

        return Result()

    monkeypatch.setattr(ai.httpx, "post", reply)
    conf = ModelConfig(
        name="m", enabled=True, base_url="https://example.org/v1", remote_purposes=["profile"]
    )
    with pytest.raises(ValueError):
        ai.draft(conf, "开发", False)
    with pytest.raises(ValueError):
        ai.draft(conf, "13812345678", True)
    with pytest.raises(ValueError):
        ai.ask(conf, "adapter", "", {})
    assert not calls
    assert ai.draft(conf, "想做开发", True)["profile"]["name"] == "后端"
    assert len(calls) == 1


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
    model = ModelConfig(enabled=True, name="test")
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


def test_chat_and_probe(client, monkeypatch):
    state = client.get("/api/status").json()
    client.headers["x-career-watchdog-token"] = state["token"]
    conf = state["settings"]
    conf["model"].update(name="model", enabled=True)
    assert client.put("/api/settings", json=conf).is_success
    calls = []

    def reply(config, instruction, payload):
        calls.append(payload)
        if "text" in payload:
            return {
                "profile": {"locations": ["深圳"], "weights": {"salary": 0}},
                "question": "期望薪资？",
            }
        return {"ok": True}

    monkeypatch.setattr(ai, "_complete", reply)
    assert client.post("/api/model/test").json()["ok"]
    assert client.get("/api/status").json()["model_state"]["name"] == "model"
    assert calls == [{"message": "hello"}]
    turn = {
        "text": "深圳",
        "history": [{"role": "assistant", "content": "想在哪工作？"}],
        "current": {"name": "后端", "roles": ["开发"]},
        "reviewed": True,
        "target": conf["model"]["base_url"] + " · model",
    }
    assert client.post("/api/profiles/draft", json=turn).json()["profile"] == {
        "locations": ["深圳"]
    }
    assert calls[-1]["history"] == turn["history"]
    assert calls[-1]["current"]["roles"] == ["开发"]
    turn["current"]["name"] = "13812345678"
    assert client.post("/api/profiles/draft", json=turn).status_code == 400
    assert len(calls) == 2
    conf["model"]["enabled"] = False
    client.put("/api/settings", json=conf)
    assert client.get("/api/status").json()["model_state"] is None
    assert not client.post("/api/model/test").json()["ok"]


def test_limits_and_activation(client):
    state = client.get("/api/status").json()
    client.headers["x-career-watchdog-token"] = state["token"]
    assert all(s["job_limit"] == 50 for s in state["sites"])
    for value in [0, -1, 501, 1.5, True]:
        assert client.patch("/api/scopes/1", json={"job_limit": value}).status_code == 422
    assert client.patch("/api/scopes/1", json={"job_limit": 8}).json()["job_limit"] == 8
    assert client.get("/api/sites").json()[1]["job_limit"] == 50
    a, b = [
        client.post("/api/profiles", json={"profile": {"name": name}, "activate": True}).json()
        for name in ["后端", "数据"]
    ]
    client.post("/api/profiles/activate", json={**b, "active": False})
    active = [p["id"] for p in client.get("/api/status").json()["profiles"] if p["active"]]
    assert active == [a["id"]]
