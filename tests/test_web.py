import io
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
        yield test


def test_api_boundary_and_profile(client):
    result = client.get("/api/status").json()
    assert len(result["sites"]) == 3
    assert client.get("/", headers={"host": "untrusted.test"}).status_code == 403
    assert client.post("/api/check").status_code == 403
    client.headers["x-career-watchdog-token"] = result["token"]
    assert client.post("/api/check", headers={"origin": "https://other.com"}).status_code == 403
    assert client.post("/api/check").status_code == 400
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
    client.post("/api/profiles/activate", json={})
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
