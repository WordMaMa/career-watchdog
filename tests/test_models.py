"""离线校验模型顺序、用途隔离和密钥绑定。"""

import json
import secrets

import httpx
import pytest

from career_watchdog import ai
from career_watchdog.settings import ModelConfig, settings_at


def test_keys_and_fallback(monkeypatch):
    first, second = secrets.token_urlsafe(20), secrets.token_urlsafe(20)
    calls = []

    def reply(url, **options):
        calls.append((options["json"]["model"], options["headers"].get("Authorization")))
        if len(calls) == 1:
            raise httpx.ReadTimeout("模拟超时")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps({"links": [], "more": False})}}]},
        )

    monkeypatch.setattr(ai.httpx, "post", reply)
    models = [
        ModelConfig(name="停用"),
        ModelConfig(name="其他用途", enabled=True, purposes=["adapter"]),
        ModelConfig(name="首选", enabled=True, api_key=first),
        ModelConfig(name="备选", enabled=True, api_key=second),
        ModelConfig(name="未访问", enabled=True),
    ]
    assert ai.ask(models, "discovery", "", {})["links"] == []
    assert [name for name, _ in calls] == ["首选", "备选"]
    assert calls[0][1] != calls[1][1] and all(value for _, value in calls)


@pytest.mark.parametrize(
    "invalid",
    [
        {"job": 1, "profile": 1, "relevance": 101},
        {"job": 1, "profile": 1, "relevance": -1},
        {"job": 1, "profile": 1, "relevance": True},
        {"job": 2, "profile": 1, "relevance": 99},
        {"job": 1, "profile": 2, "relevance": 99},
        {"job": 1, "profile": 1, "relevance": 99, "url": "https://example.org"},
    ],
)
def test_invalid_replies_and_exhaustion(monkeypatch, invalid):
    models = [ModelConfig(name=name, enabled=True) for name in ["甲", "乙"]]
    calls = []

    def reply(model, *args):
        calls.append(model.name)
        return {"links": [invalid], "more": True}

    monkeypatch.setattr(ai, "_complete", reply)
    with pytest.raises(ValueError, match="已尝试"):
        ai.ask(models, "discovery", "", {"jobs": [{}], "statements": ["研发"]})
    assert calls == ["甲", "乙"]


def test_local_migration(tmp_path):
    path = tmp_path / "config/local.json"
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "model": {
                    "base_url": "https://one.example.org/v1",
                    "name": "first",
                    "enabled": True,
                    "remote_purposes": ["adapter"],
                },
                "interval_minutes": 30,
            }
        ),
        encoding="utf8",
    )
    key = secrets.token_urlsafe(24)
    env = tmp_path / ".env"
    env.write_text(f"CAREER_WATCHDOG_API_KEY={key}\nCAREER_WATCHDOG_PORT=8000\n", encoding="utf8")
    config = settings_at(tmp_path)
    assert config.interval_minutes == 30
    assert json.loads(path.read_bytes())["models"][0]["api_key"] == key
    assert key not in config.model_dump_json()
    assert env.read_text() == "CAREER_WATCHDOG_PORT=8000\n"
    assert config.models[0].purposes == ["discovery", "adapter"]
    assert settings_at(tmp_path) == config

    # 手工填写的新列表优先，不能由旧的单模型配置覆盖。
    path.write_text(
        json.dumps({"model": {"name": "first"}, "models": [{"name": "second"}]}),
        encoding="utf8",
    )
    assert [m.name for m in settings_at(tmp_path).models] == ["second"]
    assert "model" not in json.loads(path.read_bytes())


def test_upgrade_model_purposes(tmp_path):
    path = tmp_path / "config/local.json"
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "models": [
                    {"name": "a", "enabled": True, "purposes": ["analysis"]},
                    {"name": "b", "enabled": True, "purposes": ["profile", "adapter", "analysis"]},
                ],
                "digest_min_score": 5,
                "solo_min_score": 80,
            }
        ),
        encoding="utf8",
    )
    settings = settings_at(tmp_path)
    assert not settings.models[0].enabled
    assert settings.models[1].purposes == ["discovery", "adapter"]
    assert settings_at(tmp_path) == settings
    assert "solo_min_score" not in json.loads(path.read_bytes())
