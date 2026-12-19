"""通过模拟扫码、长轮询和超时检查微信绑定的保存边界。"""

import secrets

import pytest

from career_watchdog import channel
from career_watchdog.accounts import Accounts
from career_watchdog.settings import Profile, save_json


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


@pytest.mark.parametrize(
    "response,expected",
    [
        ({"message_id": "demo"}, "accepted"),
        ({"message_id": "demo", "ret": 1}, "unknown"),
        ({"message_id": "demo", "errcode": 1}, "unknown"),
        ({}, "unknown"),
    ],
)
def test_message_receipt(tmp_path, monkeypatch, response, expected):
    account = channel.WeChat(tmp_path / "demo.json", "测试", True)
    account.account = dict(
        user="test",
        token=secrets.token_urlsafe(24),
        confirmed=True,
        context="test",
        base=channel.WECHAT,
    )
    monkeypatch.setattr(channel, "request", lambda *args: response)
    assert account.send("**岗位预览**", "demo")[0] == expected


def pending_message(store, profile_id, account_id):
    store.write(
        """INSERT INTO messages(account_id,profile_id,client_id,body,status,created)
        VALUES(?,?,?,?, 'pending', '2026-01-01T00:00:00+00:00')""",
        (account_id, profile_id, secrets.token_hex(8), "内容"),
    )


def valid_credentials():
    return dict(
        token=secrets.token_urlsafe(24),
        user="one",
        base=channel.WECHAT,
        confirmed=True,
        context="test",
    )


def test_unbind_account_from_wechat_side(service):
    store = service.store
    store.save_account("wx", "接收账号", True)
    saved = store.save_profile(
        Profile(name="后端", statement="Python 后端"), None, None, True, ["wx"]
    )
    pending_message(store, saved["id"], "wx")
    store.unbind_account("wx")
    assert store.accounts()[0]["profile_id"] is None
    assert store.profiles()[0]["accounts"] == []
    assert store.read("SELECT status,body FROM messages")[0] == {
        "status": "cancelled",
        "body": "",
    }
    store.unbind_account("wx")
    with pytest.raises(ValueError, match="微信账号不存在"):
        store.unbind_account("missing")
    profile = store.profiles()[0]
    store.save_profile(
        Profile(name="后端", statement="Python 后端"),
        saved["id"],
        profile["version"],
        True,
        ["wx"],
    )
    assert store.accounts()[0]["profile_id"] == saved["id"]


def test_delete_bound_enabled_account(service):
    folder = service.channel.folder / "accounts"
    store = service.store
    store.save_account("wx", "接收账号", True)
    saved = store.save_profile(
        Profile(name="后端", statement="Python 后端"), None, None, True, ["wx"]
    )
    path = folder / "wx.json"
    save_json(path, valid_credentials())
    manager = Accounts(service.root, store, service.stop)
    channel = manager.get("wx")
    assert channel.ready and channel.enabled
    pending_message(store, saved["id"], "wx")
    manager.remove("wx")
    assert "wx" not in manager.channels and not path.exists()
    assert not store.accounts()
    assert store.profiles()[0]["accounts"] == []
    assert store.read("SELECT status,body FROM messages")[0] == {
        "status": "cancelled",
        "body": "",
    }
    assert channel.removed and not channel.enabled


def test_delete_account_rejects_active_binding(service):
    store = service.store
    store.save_account("wx", "接收账号", True)
    path = service.channel.folder / "accounts" / "wx.json"
    save_json(path, valid_credentials())
    manager = Accounts(service.root, store, service.stop)
    manager.rebind("wx")
    with pytest.raises(ValueError, match="结束绑定"):
        manager.remove("wx")
    assert store.accounts() and path.exists()


def test_delete_account_rejects_sending_message(service):
    store = service.store
    store.save_account("wx", "接收账号", True)
    saved = store.save_profile(
        Profile(name="后端", statement="Python 后端"), None, None, True, ["wx"]
    )
    path = service.channel.folder / "accounts" / "wx.json"
    save_json(path, valid_credentials())
    manager = Accounts(service.root, store, service.stop)
    pending_message(store, saved["id"], "wx")
    store.write("UPDATE messages SET status='sending'")
    with pytest.raises(ValueError, match="正在发送"):
        manager.remove("wx")
    assert "wx" in manager.channels
    assert store.accounts()[0]["id"] == "wx"
    assert path.exists()
    assert store.read("SELECT status FROM messages")[0]["status"] == "sending"
