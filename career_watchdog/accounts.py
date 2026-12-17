"""统一管理微信接收账号，凭证留在本机，投递队列按账号隔离。"""

import logging
import threading
from pathlib import Path

from .channel import WeChat
from .delivery import deliver
from .storage import Store, new_id

LOG = logging.getLogger(__name__)


class Accounts:
    """协调账号配置、扫码绑定和独立投递任务。"""

    def __init__(self, root: Path, store: Store, stop: threading.Event) -> None:
        self.folder = root / "data/wechat"
        self.store = store
        self.stop = stop
        self.lock = threading.RLock()
        self.running = False
        self.channels: dict[str, WeChat] = {}
        for row in store.accounts():
            account_id = row["id"]
            channel = WeChat(self._path(account_id), row["label"], bool(row["enabled"]))
            if channel.enabled and not channel.account:
                self.store.save_account(account_id, channel.label, False)
                channel.enabled = False
            self.channels[account_id] = channel
        # 原账号继续使用原文件，避免复制密钥或把待发消息交给新账号。
        if "legacy" not in self.channels and self._path("legacy").exists():
            channel = WeChat(self._path("legacy"), "原微信账号", False)
            channel.enabled = bool(channel.account.get("confirmed"))
            self.store.save_account("legacy", channel.label, channel.enabled)
            self.channels["legacy"] = channel

    def _path(self, account_id: str) -> Path:
        if account_id == "legacy":
            return self.folder / "state.json"
        return self.folder / "accounts" / f"{account_id}.json"

    def get(self, account_id: str) -> WeChat:
        """获取本机已登记的账号。"""
        with self.lock:
            if account_id not in self.channels:
                raise ValueError("微信账号不存在，请刷新")
            return self.channels[account_id]

    def status(self) -> dict:
        """仅返回账号摘要，凭证和微信身份不进入接口响应。"""
        with self.lock:
            bindings = {a["id"]: a["profile_id"] for a in self.store.accounts()}
            accounts = [
                dict(id=key, profile_id=bindings.get(key), **ch.status())
                for key, ch in self.channels.items()
            ]
        return {
            "accounts": accounts,
            "enabled_count": sum(a["enabled"] for a in accounts),
            "ready_count": sum(a["enabled"] and a["ready"] for a in accounts),
        }

    def add(self, label: str) -> str:
        """新建账号，完成扫码和接收确认后可选择启用。"""
        with self.lock:
            account_id = new_id()
            channel = WeChat(self._path(account_id), label, False)
            self.store.save_account(account_id, label, False)
            self.channels[account_id] = channel
            return account_id

    def update(self, account_id: str, label: str | None, enabled: bool | None) -> None:
        """独立变更备注或开关，已失效的账号可随时停用。"""
        with self.lock:
            channel = self.get(account_id)
            with channel.lock:
                if enabled and (
                    channel.binding
                    or not channel.account.get("confirmed")
                    or channel.account.get("invalid")
                ):
                    raise ValueError("请先完成绑定并确认接收人")
                label = channel.label if label is None else label
                enabled = channel.enabled if enabled is None else enabled
                self.store.save_account(account_id, label, enabled)
                channel.label, channel.enabled = label, enabled

    def remove(self, account_id: str) -> None:
        """删除本地凭证并停止此账号的后台工作。"""
        with self.lock:
            channel = self.get(account_id)
            with channel.lock:
                if channel.binding or channel.enabled:
                    raise ValueError("请先结束绑定并关闭此账号的推送")
                self.store.remove_account(account_id)
                channel.file.unlink(missing_ok=True)
                channel.removed = True
                channel.account = {}
                del self.channels[account_id]

    def bind(self, account_id: str) -> None:
        """同一微信仅能绑定一次，重新绑定必须使用原接收人。"""
        channel = self.get(account_id)

        def accept(credentials: dict) -> None:
            with self.lock, channel.lock:
                if channel.cancelled.is_set() or channel.removed or self.stop.is_set():
                    return
                if channel.account and channel.account.get("user") != credentials["user"]:
                    raise ValueError("请使用原微信重新绑定")
                for other in self.channels.values():
                    if other is channel:
                        continue
                    if other.account.get("user") == credentials["user"] or (
                        credentials["bot"] and other.account.get("bot") == credentials["bot"]
                    ):
                        raise ValueError("该微信已绑定其他账号")
                first = not channel.account
                channel.save_credentials(credentials)
                if first and self.running:
                    self._start_account(account_id, channel)

        channel.bind(self.stop, accept)

    def start(self) -> None:
        """为已绑定账号启动后台工作，新绑定的账号在保存后启动。"""
        with self.lock:
            if self.running:
                return
            self.running = True
            for account_id, channel in self.channels.items():
                if channel.account:
                    self._start_account(account_id, channel)

    def _start_account(self, account_id: str, channel: WeChat) -> None:
        def outgoing() -> None:
            while not self.stop.is_set() and not channel.removed:
                try:
                    if channel.enabled:
                        deliver(self.store, account_id, channel)
                except Exception as exc:
                    LOG.warning(
                        "账号投递失败，账号编号 %s，异常类型 %s", account_id, type(exc).__name__
                    )
                self.stop.wait(5)

        threading.Thread(target=channel.listen, args=(self.stop,), daemon=True).start()
        threading.Thread(target=outgoing, daemon=True).start()
