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
        self.pending: dict[str, WeChat] = {}
        for row in store.accounts():
            account_id = row["id"]
            channel = WeChat(self._path(account_id), row["label"], bool(row["enabled"]))
            # 旧版在扫码前就登记了备注。清除未完成的登记，保留已有文件供恢复。
            if not channel.file.exists() or (channel.account and not channel.bound):
                self.store.remove_account(account_id)
                continue
            if channel.enabled and not channel.ready:
                self.store.save_account(account_id, channel.label, False)
                channel.enabled = False
            self.channels[account_id] = channel
        # 原账号继续使用原文件，避免复制密钥或把待发消息交给新账号。
        if "legacy" not in self.channels and self._path("legacy").exists():
            channel = WeChat(self._path("legacy"), "原微信账号", False)
            if channel.bound:
                channel.enabled = channel.ready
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
        """新账号仅在内存等待，数据库中还不可见。"""
        with self.lock:
            if any(c.label == label for c in self.channels.values()) or any(
                c.label == label and not c.cancelled.is_set() for c in self.pending.values()
            ):
                raise ValueError("账号名称已存在，请换一个名称")
            account_id = new_id()
            channel = WeChat(self._path(account_id), label, False)
            channel.prepare()
            self.pending[account_id] = channel
            return account_id

    def rebind(self, account_id: str) -> None:
        """重新绑定失败时仍保留原来的身份和会话。"""
        with self.lock:
            channel = self.get(account_id)
            if account_id in self.pending:
                raise ValueError("账号正在绑定")
            channel.prepare()
            self.pending[account_id] = channel

    def binding(self, account_id: str) -> WeChat:
        """仅允许本次扫码流程读取二维码和提交验证码。"""
        with self.lock:
            if account_id not in self.pending:
                raise ValueError("绑定流程已结束")
            return self.pending[account_id]

    def update(self, account_id: str, label: str | None, enabled: bool | None) -> None:
        """独立变更备注或开关，已失效的账号可随时停用。"""
        with self.lock:
            channel = self.get(account_id)
            with channel.lock:
                if enabled and not channel.ready:
                    raise ValueError("请先完成扫码和首条消息验证")
                label = channel.label if label is None else label
                enabled = channel.enabled if enabled is None else enabled
                self.store.save_account(account_id, label, enabled)
                channel.label, channel.enabled = label, enabled

    def remove(self, account_id: str) -> None:
        """删除本地凭证并停止后台工作，已绑定画像或开启推送的账号也可删除。"""
        with self.lock:
            channel = self.get(account_id)
            if channel.binding or account_id in self.pending:
                raise ValueError("请先结束绑定再删除该微信")
            with channel.lock:
                self.store.remove_account(account_id)
                channel.file.unlink(missing_ok=True)
                channel.enabled = False
                channel.removed = True
                channel.account = {}
                del self.channels[account_id]

    def bind(self, account_id: str) -> None:
        """同一微信仅能绑定一次，重新绑定必须使用原接收人。"""
        channel = self.binding(account_id)

        def accept(credentials: dict) -> None:
            with self.lock, channel.lock:
                channel._remaining(self.stop)
                if channel.removed or self.pending.get(account_id) is not channel:
                    raise ValueError("已取消绑定")
                if channel.account and channel.account.get("user") != credentials["user"]:
                    raise ValueError("请使用原微信重新绑定")
                for other in self.channels.values():
                    if other is channel:
                        continue
                    if other.account.get("user") == credentials["user"] or (
                        credentials["bot"] and other.account.get("bot") == credentials["bot"]
                    ):
                        raise ValueError("该微信已绑定其他账号")
                first = account_id not in self.channels
                if first:
                    self.store.save_account(account_id, channel.label, False)
                try:
                    channel.save_credentials(credentials)
                except OSError:
                    if first:
                        self.store.remove_account(account_id)
                    raise
                self.channels[account_id] = channel
                if first and self.running:
                    self._start_account(account_id, channel)

        try:
            channel.bind(self.stop, accept)
        finally:
            with self.lock:
                self.pending.pop(account_id, None)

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
