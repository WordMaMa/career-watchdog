"""Typed configuration and local paths."""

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
Purpose = Literal["profile", "adapter", "analysis"]
LOCAL = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_max_length=50000)


class ModelConfig(Input):
    enabled: bool = False
    base_url: str = "http://127.0.0.1:11434/v1"
    name: str = Field(default="", max_length=128)
    timeout_seconds: int = Field(default=45, ge=3, le=180)
    remote_purposes: list[Purpose] = []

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
            or (self.enabled and not self.name)
        ):
            raise ValueError("检查模型名称和地址，远程服务仅支持 HTTPS")
        return self


class Settings(Input):
    interval_minutes: int = Field(default=60, ge=1, le=10080)
    site_budget_minutes: int = Field(default=50, ge=1, le=1440)
    solo_min_score: int = Field(default=80, ge=0, le=100)
    digest_min_score: int = Field(default=0, ge=0, le=100)
    digest_max_jobs: int = Field(default=5, ge=1, le=20)
    text_budget_chars: int = Field(default=1200, ge=400, le=4000)
    model: ModelConfig = ModelConfig()

    @model_validator(mode="after")
    def thresholds(self) -> Self:
        if self.digest_min_score > self.solo_min_score:
            raise ValueError("汇总底线不能高于单发门槛")
        return self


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
    return Settings.model_validate_json(path.read_bytes())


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
