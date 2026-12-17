"""管理应用配置、运行目录和日志轮转。"""

import json
import logging
import os
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
Purpose = Literal["discovery", "adapter"]
LOCAL = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=50000)


class Profile(Input):
    """仅保存用户指定的名称和求职宣言。"""

    name: str = Field(min_length=1, max_length=60)
    statement: str = Field(min_length=1, max_length=2000)


class ModelConfig(Input):
    enabled: bool = False
    base_url: str = "http://127.0.0.1:11434/v1"
    name: str = Field(min_length=1, max_length=128)
    api_key_env: str = Field(
        default="", max_length=128, pattern=r"^(?:CAREER_WATCHDOG_(?:[A-Z0-9_]+_)?API_KEY)?$"
    )
    timeout_seconds: int = Field(default=45, ge=3, le=180)
    purposes: list[Purpose] = Field(default_factory=lambda: ["discovery"])

    @property
    def remote(self) -> bool:
        return urlsplit(self.base_url).hostname not in LOCAL

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        u = urlsplit(self.base_url)
        if (
            not u.hostname
            or u.username is not None
            or u.query
            or u.fragment
            or "\\" in self.base_url
            or u.scheme not in ("http", "https")
            or (self.remote and u.scheme != "https")
            or any(c.isspace() for c in self.base_url)
            or (u.port is not None and u.port == 0)
            or not self.purposes
        ):
            raise ValueError("检查模型名称和地址，远程服务仅支持 HTTPS")
        return self


class ModelList(Input):
    """配置顺序就是请求优先级。"""

    models: list[ModelConfig] = Field(max_length=32)

    @model_validator(mode="after")
    def validate_models(self) -> Self:
        """同一接口的同一个模型与密钥组合只需要登记一次。"""
        keys = [(m.base_url.rstrip("/"), m.name, m.api_key_env) for m in self.models]
        if len(set(keys)) != len(keys):
            raise ValueError("请移除重复的模型配置")
        return self


class Settings(ModelList):
    models: list[ModelConfig] = Field(default_factory=list, max_length=32)
    interval_minutes: int = Field(default=60, ge=1, le=10080)
    site_budget_minutes: int = Field(default=50, ge=1, le=1440)
    digest_max_jobs: int = Field(default=5, ge=1, le=20)
    text_budget_chars: int = Field(default=1200, ge=400, le=4000)


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf8"
    ) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
    os.replace(tmp.name, path)


def settings_at(root: Path) -> Settings:
    path = root / "config/local.json"
    if not path.exists():
        defaults = ROOT / "config/default.example.json"
        save_json(path, Settings.model_validate_json(defaults.read_bytes()).model_dump())
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("本地配置应为对象")
    original = data.copy()
    previous = data.pop("model", None)
    if previous and "models" not in data:
        remote = urlsplit(previous.get("base_url", "")).hostname not in LOCAL
        purposes = previous.pop("remote_purposes", [])
        if not remote:
            purposes = ["adapter"]
        previous["purposes"] = ["profile", *purposes]
        previous["api_key_env"] = "CAREER_WATCHDOG_API_KEY" if remote else ""
        data["models"] = [previous] if previous.get("name") else []
    for key in ("solo_min_score", "digest_min_score"):
        data.pop(key, None)
    # 仅允许原画像用途迁移到岗位探索，原来只做摘要的接口不能自动接收宣言。
    if isinstance(data.get("models"), list):
        data["models"] = [_upgrade_model(m) for m in data["models"]]
    settings = Settings.model_validate(data)
    if data != original:
        save_json(path, settings.model_dump())
    return settings


def _upgrade_model(model: dict) -> dict:
    if not isinstance(model, dict) or not isinstance(model.get("purposes"), list):
        return model
    uses = model["purposes"]
    if "profile" not in uses and "analysis" not in uses:
        return model
    values = ["discovery" if p == "profile" else p for p in uses if p != "analysis"]
    if not values:
        return {**model, "enabled": False, "purposes": ["discovery"]}
    return {**model, "purposes": list(dict.fromkeys(values))}


def setup_logs(root: Path) -> None:
    folder = root / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    out = RotatingFileHandler(
        folder / "service.log", maxBytes=5 * 1024**2, backupCount=5, encoding="utf8"
    )
    out.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("career_watchdog")
    logger.setLevel(logging.INFO)
    logger.addHandler(out)
    logger.propagate = False
