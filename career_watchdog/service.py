"""编排定时任务和手动任务，避免阻塞管理页面。"""

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from . import ai
from .accounts import Accounts
from .builder import Builder
from .delivery import queue
from .matching import Profile, best_match, union_profile
from .selection import select_jobs
from .settings import ModelConfig, ModelList, Settings, save_json, settings_at
from .sources import (
    BUILTINS,
    Restricted,
    Rules,
    browser_page,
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


class Cancelled(Exception):
    """用户停止同步或来源状态已变化。"""


class Service:
    def __init__(self, root: Path):
        self.root = root
        self.settings = settings_at(root)
        self.store = Store(root)
        self.builder = Builder(self.store, root)
        self.stop = threading.Event()
        self.channel = Accounts(root, self.store, self.stop)
        for key, (company, label, url, rules) in BUILTINS.items():
            self.store.register(key, company, public_url(url), url, label, rules.model_dump())
        self.tasks = {}
        self.checks: dict[int, tuple[threading.Event, dict]] = {}
        self.slots = threading.BoundedSemaphore(3)
        self.probes: dict[int, dict] = {}
        self.consent_path = root / "data/profile-consent.json"
        self.consent = ""
        if self.consent_path.is_file():
            try:
                saved = json.loads(self.consent_path.read_bytes())
                if isinstance(saved, dict) and saved.get("target") == self.profile_target():
                    self.consent = saved["target"]
            except (ValueError, OSError):
                LOG.warning("画像授权文件不可用，请重新勾选")
        self.lock = threading.RLock()
        self.process_lock = threading.Lock()
        self.next_run = self.next_slot()

    def next_slot(self) -> int:
        interval = self.settings.interval_minutes * 60
        return (int(time.time()) // interval + 1) * interval

    def profile_target(self, settings: Settings | None = None) -> str:
        """授权只匹配已启用的画像模型及其地址，调整先后顺序不影响授权。"""
        return digest(
            sorted(
                (m.base_url.rstrip("/"), m.name)
                for m in ai.candidates((settings or self.settings).models, "profile")
            )
        )

    def profile_access(self) -> dict:
        """返回当前可接收画像的模型和本机记住的授权状态。"""
        with self.lock:
            target = self.profile_target()
            return dict(target=target, allowed=self.consent == target)

    def authorize(self, target: str, allowed: bool) -> dict:
        """仅在用户主动勾选或取消时更新本机授权。"""
        with self.lock:
            if target != self.profile_target():
                raise ValueError("画像模型已更改，请刷新后确认")
            value = target if allowed else ""
            save_json(self.consent_path, {"target": value})
            self.consent = value
            return self.profile_access()

    def profile_models(self, target: str) -> list[ModelConfig]:
        """在请求开始前复核授权，固定本轮允许接收资料的模型。"""
        with self.lock:
            if not self.consent or self.consent != target or target != self.profile_target():
                raise ValueError("请先勾选画像助手授权，模型变更后需重新确认")
            return ai.candidates(self.settings.models, "profile")

    def configure(self, settings: Settings, *, persist: bool = True) -> None:
        """原子写入配置，变更画像接收方时撤销之前的授权。"""
        with self.lock:
            new_target = self.profile_target(settings)
            if self.consent and self.consent != new_target:
                save_json(self.consent_path, {"target": ""})
                self.consent = ""
            if persist:
                save_json(self.root / "config/local.json", settings.model_dump())
            if settings.models != self.settings.models:
                self.probes.clear()
            self.settings = settings
            self.next_run = self.next_slot()

    def update_models(self, config: ModelList) -> None:
        """批量更新模型，保留其他设置。"""
        with self.lock:
            self.configure(self.settings.model_copy(update={"models": config.models}))

    def reload_settings(self) -> None:
        """从本机配置文件读取并校验完整设置，失败时保留当前运行配置。"""
        with self.lock:
            path = self.root / "config/local.json"
            try:
                settings = Settings.model_validate_json(path.read_bytes())
            except (OSError, ValueError):
                raise ValueError("无法加载本地配置，请检查文件内容") from None
            self.configure(settings, persist=False)

    def probe(self, index: int | None = None) -> dict:
        """探测指定模型，未指定时按顺序查找首个可用模型。"""
        models = self.settings.models
        if index is not None and not 0 <= index < len(models):
            raise ValueError("模型不存在，请刷新")
        result = dict(ok=False, message="请先启用模型")
        for position, model in enumerate(models):
            if (index is None and not model.enabled) or (index is not None and position != index):
                continue
            started = time.monotonic()
            try:
                ai.probe(model)
                message = "可用"
                ok = True
            except ValueError as exc:
                message = error_message(exc)
                ok = False
            result = dict(
                ok=ok,
                message=message,
                name=model.name,
                index=position,
                checked=now(),
                elapsed_ms=round((time.monotonic() - started) * 1000),
            )
            with self.lock:
                if self.settings.models != models:
                    raise ValueError("模型配置已更改，请重新探测")
                self.probes[position] = result
            if ok:
                break
        return result

    def progress(self) -> dict:
        """返回轻量的在途状态，不附带个人材料或微信凭据。"""
        with self.lock:
            return {scope: task.copy() for scope, (_, task) in self.checks.items()}

    def recent_tasks(self) -> list[dict]:
        """返回最近的任务快照，避免响应序列化时后台继续修改。"""
        with self.lock:
            return [t.copy() for t in list(self.tasks.values())[-20:][::-1]]

    def status(self) -> dict:
        return dict(
            stats=self.store.stats(),
            sites=self.store.sites(),
            profiles=self.store.profiles(),
            tasks=self.recent_tasks(),
            progress=self.progress(),
            probes=self.probes.copy(),
            profile_access=self.profile_access(),
            next_run=datetime.fromtimestamp(self.next_run, UTC).isoformat(),
            channel=self.channel.status(),
            settings=self.settings.model_dump(),
        )

    def submit(
        self, name: str, group: str, action: Callable, *, scope: int | None = None, limit: int = 0
    ) -> str:
        with self.lock:
            if any(
                t["status"] in {"running", "stopping"}
                and t["group"] == group
                and (scope is None or t.get("scope") in (None, scope))
                for t in self.tasks.values()
            ):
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
            if scope is not None:
                task.update(
                    scope=scope, limit=limit, pages=0, scanned=0, collected=0, message="等待同步"
                )
                self.checks[scope] = (threading.Event(), task)
            self.tasks[task_id] = task
            for k in list(self.tasks)[:-40]:
                if self.tasks[k]["status"] not in {"running", "stopping"}:
                    del self.tasks[k]

        def worker() -> None:
            try:
                result = action()
                outcome = dict(status="complete", message="已完成", result=result)
                LOG.info("任务完成，任务编号 %s", task_id)
            except Cancelled:
                outcome = dict(status="cancelled", message="已终止")
            except Exception as exc:
                outcome = dict(status="failed", message=error_message(exc))
                LOG.warning("任务失败，任务编号 %s，异常类型 %s", task_id, type(exc).__name__)
            with self.lock:
                task.update(outcome)
                if scope is not None:
                    self.checks.pop(scope, None)

        threading.Thread(target=worker, daemon=True).start()
        return task_id

    def cancel(self, scope: int | None = None) -> int:
        """只终止当前同步，不更改定时计划、来源验证或微信任务。"""
        stopped = 0
        with self.lock:
            for key, (event, task) in self.checks.items():
                if (scope is None or key == scope) and not event.is_set() and not task.get("saved"):
                    event.set()
                    task.update(status="stopping", message="正在终止，等待当前操作结束")
                    stopped += 1
        return stopped

    def check(self, scope: int | None = None, *, manual: bool = False) -> list[str]:
        """每个来源独立运行，手动启动不要求开启定时计划。"""
        sites = [
            s
            for s in self.store.sites()
            if (s["enabled"] or manual)
            and not s["blocked"]
            and s["version"]
            and not s["paused_reason"]
            and (scope is None or scope == s["id"])
        ]
        if not sites:
            raise ValueError("没有可同步的来源，请确认版本、屏蔽和暂停状态")
        batch = self.store.batch()
        union = union_profile([p for _, _, p in self.store.targets(batch)])
        tasks = []
        for site in sites:

            def check_site(entry: dict = site) -> dict:
                return self.sync(entry, batch, manual, union)

            try:
                tasks.append(
                    self.submit(
                        site["company"] + " · " + site["label"] + " · 同步",
                        site["site_key"],
                        check_site,
                        scope=site["id"],
                        limit=site["job_limit"],
                    )
                )
            except ValueError:
                continue
        if not tasks:
            raise ValueError("所选来源正在运行任务")
        return tasks

    def sync(self, site: dict, batch: int, manual: bool, union: Profile | None) -> dict:
        """在受限并发内读取岗位，整轮完成后一次写入，终止时丢弃未提交结果。"""
        rules = Rules.model_validate(site["rules"])
        if digest(site["rules"]) != site["digest"]:
            raise ValueError("来源版本摘要不一致")
        event, task = self.checks[site["id"]]

        def alive() -> bool:
            return (
                not event.is_set()
                and not self.stop.is_set()
                and self.store.enabled(site, manual=manual)
            )

        def progress(**values: object) -> None:
            with self.lock:
                if not event.is_set():
                    task.update(values)

        while not self.slots.acquire(timeout=0.2):
            if not alive():
                raise Cancelled
        run = None
        try:
            if not alive():
                raise Cancelled
            run = self.store.begin_run(site, batch, manual)
            deadline = (
                time.monotonic()
                + min(self.settings.site_budget_minutes, self.settings.interval_minutes) * 60
            )

            def checkpoint() -> None:
                if not alive():
                    raise Cancelled
                if time.monotonic() >= deadline:
                    raise ValueError("本轮达到时间预算，请降低每轮上限或增加预算")

            progress(message="正在打开官网")
            with browser_page(site, alive) as page:
                jobs, pages, total, limited = select_jobs(
                    page,
                    site,
                    rules,
                    union,
                    self.settings,
                    checkpoint,
                    progress,
                    lambda identity: self.store.known(site["site_key"], identity),
                )
            with self.lock:
                checkpoint()
                self.store.page(site, run, jobs, pages, total, True, limited)
                task.update(saved=True, message="岗位已保存")
            return {"note": f"已同步 {len(jobs)} 个岗位，共读取 {pages} 页列表"}
        except Exception as exc:
            cancelled = isinstance(exc, Cancelled) or not alive()
            message = "本轮已终止" if cancelled else error_message(exc)
            if run is not None:
                self.store.finish(
                    run,
                    task["pages"],
                    message,
                    isinstance(exc, Restricted) and not cancelled,
                    cancelled,
                )
            if cancelled:
                raise Cancelled from None
            raise ValueError(message) from None
        finally:
            self.slots.release()

    def process(self) -> None:
        with self.process_lock:
            snapshots = {}
            for item in self.store.waiting():
                batch = item["batch"]
                if batch not in snapshots:
                    snapshots[batch] = self.store.targets(batch)
                job = json.loads(item["payload"])
                result = best_match(job, snapshots[batch], self.settings)
                result["analysis"] = ai.analyze(self.settings.models, job, result)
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
                    LOG.warning("定时检查失败，异常类型 %s", type(exc).__name__)

        def outgoing() -> None:
            while not self.stop.is_set():
                try:
                    self.process()
                except Exception as exc:
                    LOG.warning("处理岗位通知失败，异常类型 %s", type(exc).__name__)
                self.stop.wait(5)

        self.channel.start()
        for func in (schedule, outgoing):
            threading.Thread(target=func, daemon=True).start()
