"""通过模拟扫码、长轮询和超时检查微信绑定的保存边界。"""

import secrets

import pytest

from career_watchdog import channel
from career_watchdog.accounts import Accounts
from career_watchdog.settings import save_json


@pytest.mark.parametrize(
    "outcome", ["timeout", "cancel", "late", "success", "wrong", "unscanned", "old"]
)
def test_pending_only(service, monkeypatch, outcome):
    clock = [1.0]
    monkeypatch.setattr(channel, "monotonic", lambda: clock[0])
    manager = service.channel
    aid = manager.add("接收账号")
    assert not manager.status()["accounts"] and not service.store.accounts()
    flow = manager.binding(aid)
    monkeypatch.setattr(flow.cancelled, "wait", lambda seconds: flow.cancelled.is_set())

    def reply(base, endpoint, *args, **kwargs):
        if endpoint == "get_bot_qrcode":
            return {"qrcode": "abc", "qrcode_img_content": "example"}
        if endpoint == "get_qrcode_status":
            assert flow.status()["image"]
            if outcome == "unscanned":
                clock[0] += 301
                return {"status": "waiting"}
            return {
                "status": "confirmed",
                "bot_token": secrets.token_urlsafe(20),
                "ilink_user_id": "one",
            }
        assert endpoint == "getupdates" and not service.store.accounts() and not flow.file.exists()
        if outcome == "cancel":
            flow.cancel()
        if outcome == "late":
            clock[0] += 301
        if outcome == "old":
            clock[0] += 180
            return {"msgs": [{"from_user_id": "one", "context_token": "test", "create_time_ms": 1}]}
        if outcome in ("timeout", "wrong"):
            clock[0] += 180
            return (
                {"msgs": [{"from_user_id": "other", "context_token": "test"}]}
                if outcome == "wrong"
                else {}
            )
        return {"msgs": [{"from_user_id": "one", "context_token": "test"}]}

    monkeypatch.setattr(channel, "request", reply)
    if outcome == "success":
        manager.bind(aid)
        assert manager.get(aid).ready and len(service.store.accounts()) == 1
        assert manager.status()["accounts"][0]["bound"] and flow.file.exists()
    else:
        with pytest.raises(ValueError):
            manager.bind(aid)
        assert not service.store.accounts() and not manager.status()["accounts"]
        assert not flow.file.exists()
    with pytest.raises(ValueError):
        manager.binding(aid)


def test_restore_only_completed_accounts(service):
    folder = service.channel.folder / "accounts"
    for key in ["missing", "scanned", "complete"]:
        service.store.save_account(key, key, False)
    saved = dict(token=secrets.token_urlsafe(24), user="one", base=channel.WECHAT, confirmed=True)
    save_json(folder / "scanned.json", saved)
    save_json(folder / "complete.json", {**saved, "context": "test"})
    manager = Accounts(service.root, service.store, service.stop)
    assert [a["id"] for a in manager.status()["accounts"]] == ["complete"]
    assert [a["id"] for a in service.store.accounts()] == ["complete"]
    assert manager.get("complete").ready


def test_failed_rebind_preserves_session(service):
    folder = service.channel.folder / "accounts"
    service.store.save_account("original", "接收账号", True)
    saved = dict(
        token=secrets.token_urlsafe(24),
        user="one",
        base=channel.WECHAT,
        confirmed=True,
        context="test",
    )
    path = folder / "original.json"
    save_json(path, saved)
    unchanged = path.read_bytes()
    manager = Accounts(service.root, service.store, service.stop)
    manager.rebind("original")
    flow = manager.binding("original")
    assert not flow.ready
    flow.cancel()
    with pytest.raises(channel.BindingCancelled):
        manager.bind("original")
    assert flow.ready and flow.enabled and flow.account == saved
    assert path.read_bytes() == unchanged
