"""Manage recurring and manual work without blocking web requests."""

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from . import ai
from .builder import Builder
from .channel import WeChat
from .delivery import deliver, queue
from .matching import evaluate
from .settings import Settings, save_json, settings_at
from .sources import (
    BUILTINS,
    Restricted,
    Rules,
    advance,
    browser_page,
    collect,
    page_info,
    public_url,
)
from .storage import Store, digest, new_id, now

LOG = logging.getLogger(__name__)


def error_message(exc: Exception) -> str:
    if type(exc) in (Restricted, ValueError) and len(str(exc)) < 120 and "http" not in str(exc):
        return str(exc)
    if "Executable doesn't exist" in str(exc) or "spawn UNKNOWN" in str(exc):
        return "浏览器未就绪，请安装 Chromium 或设置 CAREER_WATCHDOG_BROWSER"
    return "页面或服务暂不可用，请核对配置、访问状态和定位规则"


class Service:
    def __init__(self, root: Path):
        self.root = root
        self.settings = settings_at(root)
        self.store = Store(root)
        self.builder = Builder(self.store, root)
        self.channel = WeChat(root)
        for key, (company, label, url, rules) in BUILTINS.items():
            self.store.register(key, company, public_url(url), url, label, rules.model_dump())
        self.tasks = {}
        self.lock = threading.RLock()
        self.process_lock = threading.Lock()
        self.stop = threading.Event()
        self.next_run = self.next_slot()

    def next_slot(self) -> int:
        interval = self.settings.interval_minutes * 60
        return (int(time.time()) // interval + 1) * interval

    def configure(self, settings: Settings) -> None:
        with self.lock:
            save_json(self.root / "config/local.json", settings.model_dump())
            self.settings = settings
            self.next_run = self.next_slot()

    def status(self) -> dict:
        with self.lock:
            tasks = list(self.tasks.values())[-20:][::-1]
        return dict(
            stats=self.store.stats(),
            sites=self.store.sites(),
            profiles=self.store.profiles(),
            tasks=tasks,
            next_run=datetime.fromtimestamp(self.next_run, UTC).isoformat(),
            channel=self.channel.status(),
            settings=self.settings.model_dump(),
            remote=self.settings.model.remote,
        )

    def submit(self, name: str, group: str, action: Callable) -> str:
        with self.lock:
            if any(t["status"] == "running" and t["group"] == group for t in self.tasks.values()):
                raise ValueError("任务已在运行，请稍后查看")
            task_id = new_id()
            task = {
                "id": task_id,
                "name": name,
                "group": group,
                "status": "running",
                "created": now(),
                "message": "处理中",
            }
            self.tasks[task_id] = task
            for k in list(self.tasks)[:-40]:
                if self.tasks[k]["status"] != "running":
                    del self.tasks[k]

        def worker() -> None:
            try:
                result = action()
                task.update(status="complete", message="已完成", result=result)
                LOG.info("task_complete id=%s", task_id)
            except Exception as exc:
                task.update(status="failed", message=error_message(exc))
                LOG.warning("task_failed id=%s type=%s", task_id, type(exc).__name__)

        threading.Thread(target=worker, daemon=True).start()
        return task_id

    def check(self, scope: int | None = None) -> list[str]:
        sites = [
            s
            for s in self.store.sites()
            if s["enabled"] and not s["blocked"] and (scope is None or scope == s["id"])
        ]
        if not sites:
            raise ValueError("请先在招聘来源中启用至少一个范围")
        batch = self.store.batch()
        tasks = []
        for key in dict.fromkeys(s["site_key"] for s in sites):
            ranges = [s for s in sites if s["site_key"] == key]

            def check_site(entries=ranges):
                for site in entries:
                    self.sync(site, batch)
                return {"note": "已更新岗位和匹配结果"}

            try:
                tasks.append(self.submit(ranges[0]["company"] + " · 检查更新", key, check_site))
            except ValueError:
                continue
        if not tasks:
            raise ValueError("所选来源正在检查")
        return tasks

    def sync(self, site: dict, batch: int) -> None:
        rules = Rules.model_validate(site["rules"])
        if digest(site["rules"]) != site["digest"]:
            raise ValueError("来源版本摘要不一致")
        run = self.store.begin_run(site, batch)
        started = time.monotonic()

        def alive() -> bool:
            return not self.stop.is_set() and self.store.enabled(site)

        page_no = 1
        try:
            with browser_page(site, alive) as page:
                previous = None
                while alive():
                    signature, total, more = page_info(page, site, rules)
                    if (
                        signature == previous
                        or total
                        and (page_no > total or (page_no < total and not more))
                    ):
                        raise ValueError("列表重复或分页不完整")
                    if page_no == 1 or page_no >= site["cursor"] - 1 or not more:
                        jobs = collect(
                            page,
                            site,
                            rules,
                            lambda identity: self.store.known(site["site_key"], identity),
                        )
                        if not jobs or len({j["external_id"] for j in jobs}) != len(jobs):
                            raise ValueError("样本为空或页内编号重复")
                        if not more and page_no < site["cursor"] - 1:
                            raise ValueError("范围页数已变化，请重新核验")
                        final = not more
                        self.store.page(site, run, jobs, page_no, total, final)
                        if final:
                            break
                    if (
                        time.monotonic() - started
                        >= min(self.settings.site_budget_minutes, self.settings.interval_minutes)
                        * 60
                    ):
                        raise ValueError("本轮达到时间预算，下轮继续")
                    if not alive():
                        raise ValueError("任务已取消")
                    previous = signature
                    advance(page, rules, signature)
                    page_no += 1
                else:
                    raise ValueError("任务已取消")
        except Exception as exc:
            message = error_message(exc)
            self.store.finish(run, page_no, message, isinstance(exc, Restricted))
            raise ValueError(message) from None
        finally:
            self.process()

    def process(self) -> None:
        with self.process_lock:
            for item in self.store.waiting():
                try:
                    p = self.store.profile(item["profile_id"], item["profile_version"])
                except ValueError:
                    continue
                job = json.loads(item["payload"])
                result = evaluate(job, p, self.settings)
                result["version"] = item["profile_version"]
                result["analysis"] = ai.analyze(self.settings.model, job, result)
                self.store.matched(item, result)
            queue(self.store, self.settings)

    def start(self) -> None:
        def schedule() -> None:
            while not self.stop.wait(1):
                try:
                    if time.time() >= self.next_run:
                        self.next_run = self.next_slot()
                        if any(s["enabled"] and not s["blocked"] for s in self.store.sites()):
                            self.check()
                except Exception as exc:
                    LOG.warning("schedule %s", type(exc).__name__)

        def outgoing() -> None:
            while not self.stop.is_set():
                try:
                    self.process()
                    deliver(self.store, self.channel)
                except Exception as exc:
                    LOG.warning("delivery %s", type(exc).__name__)
                self.stop.wait(5)

        for func in (schedule, outgoing, lambda: self.channel.listen(self.stop)):
            threading.Thread(target=func, daemon=True).start()
