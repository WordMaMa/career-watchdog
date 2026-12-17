"""离线校验模型顺序、用途隔离和密钥绑定。"""

import json
import secrets

import httpx
import pytest

from career_watchdog import ai
from career_watchdog.settings import ModelConfig, settings_at


def test_keys_and_fallback(monkeypatch):
    first = "CAREER_WATCHDOG_API_KEY"
    second = "CAREER_WATCHDOG_BACKUP_API_KEY"
    for key in (first, second):
        monkeypatch.setenv(key, secrets.token_urlsafe(20))
    calls = []

    def reply(url, **options):
        calls.append((options["json"]["model"], options["headers"].get("Authorization")))
        if len(calls) == 1:
            raise httpx.ReadTimeout("模拟超时")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps({"profile": {"name": "研发"}})}}]},
        )

    monkeypatch.setattr(ai.httpx, "post", reply)
    models = [
        ModelConfig(name="停用"),
        ModelConfig(name="其他用途", enabled=True, purposes=["analysis"]),
        ModelConfig(name="首选", enabled=True, api_key_env=first),
        ModelConfig(name="备选", enabled=True, api_key_env=second),
        ModelConfig(name="未访问", enabled=True),
    ]
    assert ai.draft(models, "研发", True)["profile"] == {"name": "研发"}
    assert [name for name, _ in calls] == ["首选", "备选"]
    assert calls[0][1] != calls[1][1] and all(value for _, value in calls)


def test_invalid_replies_and_exhaustion(monkeypatch):
    models = [
        ModelConfig(name=name, enabled=True, purposes=["profile", "adapter", "analysis"])
        for name in ["甲", "乙"]
    ]
    calls = []

    def invalid(model, *args):
        calls.append(model.name)
        return {"profile": {"locations": "城市"}}

    monkeypatch.setattr(ai, "_complete", invalid)
    for purpose in ("profile", "adapter", "analysis"):
        with pytest.raises(ValueError, match="已尝试"):
            ai.ask(models, purpose, "", {}, True)
    assert calls == ["甲", "乙"] * 3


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
    config = settings_at(tmp_path)
    assert config.interval_minutes == 30
    assert config.models[0].api_key_env == "CAREER_WATCHDOG_API_KEY"
    assert config.models[0].purposes == ["profile", "adapter"]
    assert settings_at(tmp_path) == config

    # 手工填写的新列表优先，不能由旧的单模型配置覆盖。
    path.write_text(
        json.dumps({"model": {"name": "first"}, "models": [{"name": "second"}]}),
        encoding="utf8",
    )
    assert [m.name for m in settings_at(tmp_path).models] == ["second"]
    assert "model" not in json.loads(path.read_bytes())
