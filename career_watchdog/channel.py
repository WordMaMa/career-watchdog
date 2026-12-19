"""管理单个微信 ClawBot 的绑定、会话和消息收发。"""

import base64
import io
import json
import logging
import secrets
import threading
from collections.abc import Callable
from pathlib import Path
from time import monotonic, time
from urllib.parse import urlsplit

import httpx
import qrcode

from .settings import save_json

LOG = logging.getLogger(__name__)
WECHAT = "https://ilinkai.weixin.qq.com"
INFO = {"channel_version": "2.4.10", "bot_agent": "OpenClaw"}


def request(
    base: str,
    endpoint: str,
    body: dict | None = None,
    token: str = "",
    params: dict | None = None,
    *,
    timeout: float = 40,
) -> dict:
    u = urlsplit(base)
    if u.scheme != "https" or not (u.hostname or "").endswith(".weixin.qq.com") or u.username:
        raise ValueError("绑定服务地址无效")
    headers = {"iLink-App-Id": "bot", "iLink-App-ClientVersion": "132106"}
    if body is not None:
        headers.update(
            {
                "AuthorizationType": "ilink_bot_token",
                "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode()).decode(),
            }
        )
    if token:
        headers["Authorization"] = f"Bearer {token}"
    result = httpx.request(
        "GET" if body is None else "POST",
        base.rstrip("/") + "/ilink/bot/" + endpoint,
        headers=headers,
        json=body,
        params=params,
        timeout=timeout,
        trust_env=False,
    )
    result.raise_for_status()
    return result.json()


class BindingCancelled(ValueError):
    """用户主动取消扫码，保留已有凭证。"""


class WeChat:
    """一个账号对应一组凭证、一个二维码流程和一个独立的长轮询。"""

    def __init__(self, file: Path, label: str, enabled: bool) -> None:
        self.file = file
        self.label = label
        self.enabled = enabled
        self.stage = "待扫码绑定"
        self.error = ""
        self.account = {}
        if file.exists():
            try:
                saved = json.loads(file.read_text(encoding="utf8"))
                if not isinstance(saved, dict) or not all(
                    isinstance(saved.get(key), str) and saved[key]
                    for key in ("token", "user", "base")
                ):
                    raise ValueError("凭证不完整")
                self.account = saved
            except (OSError, ValueError) as exc:
                self.error = "本机凭证无法读取，请恢复备份或移除后重新添加"
                LOG.warning("微信凭证读取失败，异常类型 %s", type(exc).__name__)
        self.image = ""
        self.code = ""
        self.lock = threading.RLock()
        self.binding = False
        self.cancelled = threading.Event()
        self.removed = False
        self.deadline = 0.0

    @property
    def bound(self) -> bool:
        """扫码、接收人和会话验证均成功后才视为已绑定。"""
        with self.lock:
            return bool(
                self.account.get("token")
                and self.account.get("user")
                and self.account.get("context")
                and self.account.get("confirmed")
            )

    @property
    def ready(self) -> bool:
        """仅在接收人已确认且会话可用时允许发送。"""
        with self.lock:
            return (
                self.bound
                and not self.binding
                and not self.removed
                and not self.account.get("invalid")
            )

    def status(self) -> dict:
        """只返回管理页面需要的公开状态。"""
        with self.lock:
            stage = self.stage
            if not self.binding and self.account:
                if self.account.get("invalid"):
                    stage = "凭证失效，请重新绑定"
                elif not self.bound:
                    stage = "验证未完成，请重新绑定"
                else:
                    stage = "会话就绪"
            return dict(
                label=self.label,
                enabled=self.enabled,
                stage=stage,
                error=self.error,
                image=self.image,
                bound=self.bound,
                remaining=max(0, int(self.deadline - monotonic())) if self.binding else 0,
                invalid=bool(self.account.get("invalid")),
                confirmed=bool(self.account.get("confirmed")),
                ready=self.ready,
                binding=self.binding,
                needs_code=self.binding and self.stage == "请输入手机验证码",
            )

    def save_credentials(self, account: dict) -> None:
        """原子写入本机凭证，更新内存快照，避免轮询覆盖后续绑定。"""
        with self.lock:
            save_json(self.file, account)
            self.account = account

    def verify(self, code: str) -> None:
        """验证码只交给当前正在等待的扫码流程。"""
        with self.lock:
            if (
                not self.binding
                or self.cancelled.is_set()
                or self.stage != "请输入手机验证码"
                or self.code
            ):
                raise ValueError("当前账号未等待验证码")
            self.code = code

    def cancel(self) -> None:
        """取消当前扫码，收到迟到的确认也不再写入凭证。"""
        with self.lock:
            if self.binding:
                self.cancelled.set()
                self.image = ""
                self.stage = "正在取消绑定"

    def prepare(self) -> None:
        """在启动后台任务前占用绑定流程，确保立即取消同样有效。"""
        with self.lock:
            if self.binding or self.removed:
                raise ValueError("当前账号无法开始绑定")
            if not self.account and self.file.exists():
                raise ValueError("请先恢复凭证或移除后重新添加")
            self.error = ""
            self.cancelled.clear()
            self.binding = True
            self.stage = "正在申请二维码"
            self.deadline = monotonic() + 300

    def _remaining(self, stop: threading.Event) -> float:
        if self.cancelled.is_set() or stop.is_set():
            raise ValueError("已取消绑定")
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise ValueError("绑定已超时，请重新扫码")
        return min(40, remaining)

    def _first_message(self, stop: threading.Event, credentials: dict, started: float) -> dict:
        """验证本次扫码用户的首条消息，不保存消息内容或未确认的凭证。"""
        with self.lock:
            self.image = ""
            self.stage = "请给 ClawBot 发一条消息"
        while not self.cancelled.wait(1):
            try:
                updates = request(
                    credentials["base"],
                    "getupdates",
                    dict(get_updates_buf=credentials.get("cursor", ""), base_info=INFO),
                    credentials["token"],
                    timeout=self._remaining(stop),
                )
            except httpx.TimeoutException:
                continue
            self._remaining(stop)
            if any(updates.get(k) not in (None, 0, "0") for k in ("ret", "errcode")):
                raise ValueError("会话不可用，请重新扫码")
            if updates.get("get_updates_buf"):
                credentials["cursor"] = updates["get_updates_buf"]
            for message in updates.get("msgs", []):
                if message.get("from_user_id") != credentials["user"] or not message.get(
                    "context_token"
                ):
                    continue
                stamp = message.get("create_time_ms")
                if stamp is not None and int(stamp) < int(started * 1000):
                    continue
                return {**credentials, "confirmed": True, "context": message["context_token"]}
        raise ValueError("已取消绑定")

    def bind(self, stop: threading.Event, accept: Callable[[dict], None]) -> None:
        """仅在同一次绑定的五分钟内完成扫码和首条消息后交付凭证。"""
        try:
            self._remaining(stop)
            qr = request(
                WECHAT, "get_bot_qrcode", {"local_token_list": []}, params={"bot_type": "3"}
            )
            output = io.BytesIO()
            qrcode.make(qr["qrcode_img_content"]).save(output, format="PNG")
            with self.lock:
                self._remaining(stop)
                self.image = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
                self.stage = "请使用本人微信扫码"
            started = time()
            deadline = self.deadline
            target = WECHAT
            params = {"qrcode": qr["qrcode"]}
            while monotonic() < deadline and not stop.is_set() and not self.cancelled.wait(1):
                try:
                    data = request(
                        target, "get_qrcode_status", params=params, timeout=self._remaining(stop)
                    )
                except httpx.TimeoutException:
                    continue
                self._remaining(stop)
                stage = data.get("status")
                if stage == "scaned_but_redirect":
                    target = "https://" + data["redirect_host"]
                elif stage == "scaned":
                    params.pop("verify_code", None)
                    self.stage = "请在手机上确认"
                elif stage == "need_verifycode":
                    with self.lock:
                        self.stage = "请输入手机验证码"
                    while (
                        monotonic() < deadline
                        and not stop.is_set()
                        and not self.cancelled.wait(0.5)
                    ):
                        with self.lock:
                            if self.code:
                                params["verify_code"], self.code = self.code, ""
                                self.stage = "正在核验验证码"
                                break
                    else:
                        break
                elif stage == "confirmed":
                    user = data.get("ilink_user_id")
                    if not user or not data.get("bot_token"):
                        raise ValueError("无法核验接收人")
                    credentials = self._first_message(
                        stop,
                        {
                            "token": data["bot_token"],
                            "base": data.get("baseurl") or WECHAT,
                            "user": user,
                            "bot": data.get("ilink_bot_id", ""),
                        },
                        started,
                    )
                    self._remaining(stop)
                    accept(credentials)
                    self.stage = "已绑定"
                    return
                elif stage in {"expired", "verify_code_blocked", "binded_redirect"}:
                    break
            self._remaining(stop)
            raise ValueError("二维码失效或账号已绑定，请重试")
        except Exception as exc:
            if self.cancelled.is_set() or stop.is_set():
                raise BindingCancelled("已取消绑定") from None
            self.error = (
                str(exc)
                if type(exc) is ValueError
                and str(exc)
                in {
                    "绑定已超时，请重新扫码",
                    "会话不可用，请重新扫码",
                    "该微信已绑定其他账号",
                    "请使用原微信重新绑定",
                    "无法核验接收人",
                    "二维码失效或账号已绑定，请重试",
                }
                else "绑定未完成，请重试"
            )
            raise ValueError(self.error) from None
        finally:
            with self.lock:
                self.binding = False
                self.image = ""
                self.code = ""
                if self.cancelled.is_set():
                    self.stage = "已取消绑定"
                elif not self.account:
                    self.stage = "待扫码绑定"

    def listen(self, stop: threading.Event) -> None:
        """轮询当前账号，丢弃重新绑定或移除前发起的请求结果。"""
        while not stop.wait(1):
            with self.lock:
                if self.removed:
                    return
                current = self.account
                if not self.enabled or not self.ready:
                    continue
            try:
                data = request(
                    current["base"],
                    "getupdates",
                    dict(get_updates_buf=current.get("cursor", ""), base_info=INFO),
                    current["token"],
                )
                with self.lock:
                    if self.account is not current or self.removed or self.binding:
                        continue
                    updated = current.copy()
                    if "-14" in (str(data.get("ret")), str(data.get("errcode"))):
                        updated["invalid"] = True
                    elif all(data.get(k) in (None, 0, "0") for k in ("ret", "errcode")):
                        for message in data.get("msgs", []):
                            if message.get("from_user_id") == current["user"] and message.get(
                                "context_token"
                            ):
                                updated["context"] = message["context_token"]
                        if data.get("get_updates_buf"):
                            updated["cursor"] = data["get_updates_buf"]
                    else:
                        raise ValueError("微信暂时无法接收消息")
                    if updated != current:
                        self.save_credentials(updated)
            except httpx.TimeoutException:
                continue
            except (
                httpx.HTTPError,
                ValueError,
                OSError,
                KeyError,
                TypeError,
                AttributeError,
            ) as exc:
                LOG.warning("微信会话更新失败，异常类型 %s", type(exc).__name__)
                stop.wait(10)

    def send(self, body: str, client_id: str) -> tuple[str, str]:
        """发送前复核此账号开关，结果不确定时留给用户确认。"""
        with self.lock:
            if not self.enabled or not self.ready:
                return "blocked", ""
            a = self.account
        message = dict(
            from_user_id="",
            to_user_id=a["user"],
            client_id=client_id,
            message_type=2,
            message_state=2,
            context_token=a["context"],
            item_list=[dict(type=1, text_item={"text": body})],
        )
        try:
            res = request(a["base"], "sendmessage", dict(msg=message, base_info=INFO), a["token"])
            receipt = res.get("message_id") or res.get("msg_id")
            # 微信成功响应可能仅包含消息编号，显式错误仍优先处理。
            if res.get("errcode") in (0, "0", None) and (
                str(res.get("ret")) == "0" or ("ret" not in res and receipt)
            ):
                return "accepted", str(receipt or "")
            if "-14" in (str(res.get("ret")), str(res.get("errcode"))):
                with self.lock:
                    if not self.removed and self.account.get("token") == a["token"]:
                        self.save_credentials({**self.account, "invalid": True})
                return "blocked", ""
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return "retry", ""
        except (httpx.HTTPError, ValueError, OSError, AttributeError) as exc:
            LOG.warning("微信投递结果待核实，异常类型 %s", type(exc).__name__)
        return "unknown", ""
