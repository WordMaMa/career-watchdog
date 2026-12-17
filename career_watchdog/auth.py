"""管理单用户的本地登录凭据和有时限的浏览器会话。"""

import hashlib
import json
import secrets
import threading
import time
from collections import deque
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field

COOKIE = "cw_session"
LIFETIME = 12 * 60 * 60


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=256)

    def derive(self, salt: bytes) -> str:
        """将账号与原样保留空格的密码一起派生为不可逆的校验值。"""
        pair = json.dumps([self.username.strip(), self.password], ensure_ascii=False)
        return hashlib.scrypt(
            pair.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2, dklen=32
        ).hex()


class Auth:
    def __init__(self, root: Path):
        self.path = root / "data/login.json"
        self.lock = threading.Lock()
        self.sessions: dict[str, float] = {}
        self.failures: deque[float] = deque()

    def valid(self, session: str) -> bool:
        """会话仅在当前进程内有效，凭据文件丢失时要求重新初始化。"""
        return self.sessions.get(session, 0) > time.monotonic() and self.path.is_file()

    def sign_in(self, credentials: Credentials, setup: bool) -> str:
        """串行验证，防止并发首次设置覆盖凭据，并限制短时间内的失败次数。"""
        if not credentials.username.strip() or not credentials.password.strip():
            raise ValueError("账号和密码不能为空")
        with self.lock:
            current = time.monotonic()
            while self.failures and self.failures[0] <= current - 60:
                self.failures.popleft()
            if len(self.failures) >= 8:
                raise HTTPException(429, "尝试过于频繁，请一分钟后再试")
            if setup == self.path.exists():
                raise HTTPException(409, "登录配置已变化，请刷新页面")
            if setup:
                salt = secrets.token_bytes(16)
                data = {"salt": salt.hex(), "scrypt": credentials.derive(salt)}
                try:
                    with self.path.open("x", encoding="utf8") as stream:
                        self.path.chmod(0o600)
                        json.dump(data, stream)
                except FileExistsError:
                    raise HTTPException(409, "账号已设置，请刷新页面") from None
                self.sessions.clear()
            else:
                try:
                    data = json.loads(self.path.read_bytes())
                    salt = bytes.fromhex(data["salt"])
                    expected = bytes.fromhex(data["scrypt"])
                    if len(salt) != 16 or len(expected) != 32:
                        raise ValueError
                except (OSError, ValueError, TypeError, KeyError):
                    raise HTTPException(503, "登录文件不可用，请在本机检查或恢复备份") from None
                if not secrets.compare_digest(bytes.fromhex(credentials.derive(salt)), expected):
                    self.failures.append(current)
                    raise HTTPException(401, "账号或密码不正确")
            self.failures.clear()
            self.sessions = {k: v for k, v in self.sessions.items() if v > current}
            session = secrets.token_urlsafe(32)
            self.sessions[session] = current + LIFETIME
            return session

    def logout(self, session: str) -> None:
        """注销指定浏览器中的会话。"""
        with self.lock:
            self.sessions.pop(session, None)
