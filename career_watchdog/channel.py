"""Single-person WeChat channel. Only new, locally confirmed bindings are used."""

import base64
import io
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import qrcode

from .settings import save_json

WECHAT = "https://ilinkai.weixin.qq.com"
INFO = {"channel_version": "2.4.10", "bot_agent": "OpenClaw"}


def request(
    base: str, endpoint: str, body: dict | None = None, token: str = "", params: dict | None = None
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
        timeout=40,
        trust_env=False,
    )
    result.raise_for_status()
    return result.json()


class WeChat:
    def __init__(self, root: Path):
        import json

        self.file = root / "data/wechat/state.json"
        self.account = (
            json.loads(self.file.read_text(encoding="utf8")) if self.file.exists() else {}
        )
        self.stage = "已绑定" if self.account else "未绑定"
        self.image = ""
        self.code = ""
        self.lock = threading.Lock()
        self.binding = False

    @property
    def ready(self) -> bool:
        return bool(
            self.account.get("context")
            and self.account.get("confirmed")
            and not self.binding
            and not self.account.get("invalid")
        )

    def status(self) -> dict:
        return dict(
            stage=self.stage,
            image=self.image,
            bound=bool(self.account),
            confirmed=bool(self.account.get("confirmed")),
            ready=self.ready,
            binding=self.binding,
        )

    def confirm(self) -> None:
        with self.lock:
            if not self.account or self.binding:
                raise ValueError("请先扫码绑定")
            self.account["confirmed"] = True
            save_json(self.file, self.account)

    def bind(self, stop: threading.Event) -> None:
        self.binding = True
        self.stage = "申请二维码"
        try:
            qr = request(
                WECHAT, "get_bot_qrcode", {"local_token_list": []}, params={"bot_type": "3"}
            )
            output = io.BytesIO()
            qrcode.make(qr["qrcode_img_content"]).save(output, format="PNG")
            self.image = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
            self.stage = "请使用本人微信扫码"
            deadline = time.monotonic() + 480
            target = WECHAT
            params = {"qrcode": qr["qrcode"]}
            while time.monotonic() < deadline and not stop.wait(1):
                try:
                    data = request(target, "get_qrcode_status", params=params)
                except httpx.TimeoutException:
                    continue
                stage = data.get("status")
                if stage == "scaned_but_redirect":
                    target = "https://" + data["redirect_host"]
                elif stage == "scaned":
                    self.stage = "请在手机上确认"
                elif stage == "need_verifycode":
                    self.stage = "请输入手机验证码"
                    while not self.code and time.monotonic() < deadline and not stop.wait(0.5):
                        pass
                    params["verify_code"], self.code = self.code, ""
                elif stage == "confirmed":
                    user = data.get("ilink_user_id")
                    if not user or not data.get("bot_token"):
                        raise ValueError("无法核验接收人")
                    with self.lock:
                        if self.account and self.account["user"] != user:
                            raise ValueError("接收人与原绑定不同")
                        self.account = {
                            "token": data["bot_token"],
                            "base": data.get("baseurl") or WECHAT,
                            "user": user,
                        }
                        save_json(self.file, self.account)
                    self.stage = "已绑定"
                    return
                elif stage in {"expired", "verify_code_blocked", "binded_redirect"}:
                    break
            raise ValueError("二维码失效或账号已绑定")
        finally:
            self.binding = False
            self.image = ""
            self.code = ""
            if self.stage != "已绑定":
                self.stage = "绑定未完成，请重试"

    def listen(self, stop: threading.Event) -> None:
        while not stop.wait(1):
            a = self.account
            if not a or a.get("invalid") or self.binding:
                continue
            try:
                data = request(
                    a["base"],
                    "getupdates",
                    dict(get_updates_buf=a.get("cursor", ""), base_info=INFO),
                    a["token"],
                )
                with self.lock:
                    if self.account is not a:
                        continue
                    if "-14" in (str(data.get("ret")), str(data.get("errcode"))):
                        a["invalid"] = True
                        self.stage = "绑定失效"
                    elif all(data.get(k) in (None, 0, "0") for k in ("ret", "errcode")):
                        for m in data.get("msgs", []):
                            if m.get("from_user_id") == a["user"] and m.get("context_token"):
                                a["context"] = m["context_token"]
                        if data.get("get_updates_buf"):
                            a["cursor"] = data["get_updates_buf"]
                    save_json(self.file, a)
            except Exception:
                stop.wait(10)

    def send(self, body: str, client_id: str) -> tuple[str, str]:
        a = self.account
        if not self.ready:
            return "blocked", ""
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
            if str(res.get("ret")) == "0" and res.get("errcode") in (0, "0", None):
                return "accepted", str(res.get("message_id") or res.get("msg_id") or "")
            if "-14" in (str(res.get("ret")), str(res.get("errcode"))):
                with self.lock:
                    a["invalid"] = True
                    self.stage = "绑定失效"
                    save_json(self.file, a)
                return "blocked", ""
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return "retry", ""
        except Exception:
            pass
        return "unknown", ""
