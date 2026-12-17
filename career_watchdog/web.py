"""校验本机管理页面的请求并调用应用服务。"""

import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from . import ai
from .matching import Profile, evaluate
from .materials import LIMIT, preview
from .service import Service, error_message
from .settings import ROOT, Input, Settings
from .sources import Rules
from .storage import new_id, now

STATIC = Path(__file__).parent / "static"


class ProfileRef(Input):
    id: str | None = None
    version: int | None = None


class EditProfile(ProfileRef):
    profile: Profile
    activate: bool = False
    draft: bool = False


class Turn(Input):
    text: str = Field(min_length=1, max_length=45000)
    reviewed: bool
    remote_confirmed: bool = False
    target: str


class SiteChange(Input):
    blocked: bool | None = None
    enabled: bool | None = None


class Build(Input):
    scope: int | None = None
    url: str = Field(default="", max_length=2048)
    company: str = Field(default="", max_length=70)
    focus: str = Field(min_length=1, max_length=500)


class AccountName(Input):
    label: str = Field(min_length=1, max_length=40)


class AccountChange(Input):
    label: str | None = Field(default=None, min_length=1, max_length=40)
    enabled: bool | None = Field(default=None, strict=True)


class Code(Input):
    code: str = Field(pattern=r"^\d{4,12}$")


def create_app(root: Path = ROOT, background: bool = True) -> FastAPI:
    service = Service(root)
    store = service.store
    token = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if background:
            service.start()
        yield
        service.stop.set()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        host = request.headers.get("host", "").lower()
        origin = request.headers.get("origin")
        if (
            host.split(":")[0] not in {"127.0.0.1", "localhost"}
            or (origin and origin != "http://" + host)
            or request.headers.get("sec-fetch-site") == "cross-site"
            or (
                request.method != "GET"
                and not secrets.compare_digest(
                    request.headers.get("x-career-watchdog-token", ""), token
                )
            )
        ):
            return JSONResponse({"detail": "需要从本机管理页操作，请刷新"}, 403)
        if int(request.headers.get("content-length", "0")) > LIMIT:
            return JSONResponse({"detail": "文件不能超过 10 MB"}, 413)
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return result

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "字段格式或范围有误，请检查输入"}, 422)

    @app.exception_handler(ValueError)
    async def rejected(request, exc):
        return JSONResponse({"detail": error_message(exc)}, 400)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/status")
    def status():
        return {**service.status(), "token": token}

    @app.get("/api/tasks/{task_id}")
    def task(task_id: str):
        if task_id not in service.tasks:
            raise ValueError("任务已结束，请查看来源记录")
        return service.tasks[task_id]

    @app.put("/api/settings")
    def configure(settings: Settings):
        service.configure(settings)
        return {"saved": True}

    @app.post("/api/model/test")
    def test_model():
        ai.probe(service.settings.model)
        return {"ok": True}

    @app.post("/api/materials/preview")
    async def material(request: Request, ext: str, consent: bool = False):
        if not consent:
            raise ValueError("请先确认材料已经脱敏")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > LIMIT:
                raise ValueError("文件不能超过 10 MB")
            data.extend(chunk)
        text = await run_in_threadpool(preview, root, bytes(data), ext)
        return {"text": text}

    @app.post("/api/profiles/draft")
    def generate(turn: Turn):
        model = service.settings.model
        if not turn.reviewed or turn.target != model.base_url + " · " + model.name:
            raise ValueError("请复核脱敏内容和当前服务地址")
        return ai.draft(model, turn.text, turn.remote_confirmed)

    @app.post("/api/profiles")
    def save(edit: EditProfile):
        return store.save_profile(edit.profile, edit.id, edit.version, edit.activate, edit.draft)

    @app.post("/api/profiles/activate")
    def activate(ref: ProfileRef):
        store.activate(ref.id, ref.version)
        return {"ok": True}

    @app.delete("/api/profiles/{pid}")
    def erase(pid: str):
        store.erase(pid)
        return {"ok": True}

    @app.get("/api/sites")
    def sites():
        return store.sites()

    @app.patch("/api/scopes/{scope}")
    def change(scope: int, change: SiteChange):
        store.toggle(scope, change.blocked, change.enabled)
        return store.scope(scope)

    @app.post("/api/check")
    def check(scope: int | None = None):
        return {"tasks": service.check(scope)}

    @app.post("/api/scopes/{scope}/verify", status_code=202)
    def verify(scope: int):
        site = store.scope(scope)
        if site["blocked"] or not site["version"]:
            raise ValueError("请先启用一个可用版本")
        return {
            "task_id": service.submit(
                site["company"] + " · 试运行",
                site["site_key"],
                lambda: service.builder.verify(site, Rules.model_validate(site["rules"])),
            )
        }

    @app.post("/api/adapter-tasks", status_code=202)
    def build(data: Build):
        if not service.settings.model.enabled:
            raise ValueError("请先配置模型")
        scope = data.scope or service.builder.add(
            data.company or urlsplit(data.url).hostname or "", data.url, data.focus
        )
        site = store.scope(scope)
        return {
            "task_id": service.submit(
                site["company"] + " · 生成与验证",
                site["site_key"],
                lambda: service.builder.generate(scope, data.focus, service.settings.model),
            )
        }

    @app.get("/api/sites/{key}/versions")
    def versions(key: str):
        return service.builder.versions(key)

    @app.post("/api/sites/{key}/versions/{version}/activate")
    def publish(key: str, version: int):
        service.builder.activate(key, version)
        return {"ok": True}

    @app.get("/api/jobs")
    def jobs(
        search: str = "", site: str = "", minimum: int = 0, offset: int = 0, blocked: bool = False
    ):
        return store.jobs(search[:100], site, 40, max(0, offset), blocked, minimum)

    @app.get("/api/jobs/{jid}")
    def job(jid: int):
        rows = store.jobs(job_id=jid, blocked=True)
        if not rows:
            raise ValueError("找不到岗位")
        return rows[0]

    @app.post("/api/jobs/{jid}/preview-match")
    def trial(jid: int, ref: ProfileRef):
        row = job(jid)
        if row["blocked"]:
            raise ValueError("来源已屏蔽")
        return evaluate(row["payload"], store.profile(ref.id, ref.version), service.settings)

    @app.get("/api/messages")
    def messages():
        return store.read(
            """SELECT m.id,m.created,m.body,m.status,m.attempts,m.accepted,m.account_id,
            coalesce(a.label,'已移除账号') AS account_label, coalesce(a.enabled,0) AS enabled
            FROM messages m LEFT JOIN wechat_accounts a ON a.id=m.account_id
            WHERE m.status!='cancelled' ORDER BY m.id DESC LIMIT 100"""
        )

    @app.post("/api/messages/{mid}/{action}")
    def review(mid: int, action: Literal["received", "resend"]):
        with store.open(True) as db:
            if not db.execute(
                """SELECT 1 FROM messages WHERE id=? AND body!='' AND status IN ('unknown','review')
                AND (?='received' OR (
                    EXISTS(SELECT 1 FROM wechat_accounts a WHERE a.id=messages.account_id AND a.enabled)
                    AND NOT EXISTS(SELECT 1 FROM message_items i JOIN jobs j ON j.id=i.job_id JOIN sites s USING(site_key)
                    WHERE i.message_id=messages.id AND (s.blocked OR j.stage='suppressed'))
                ))""",
                (mid, action),
            ).fetchone():
                raise ValueError("消息已处理或不可重发")
            db.execute(
                "UPDATE messages SET status=?,accepted=?,next_attempt=NULL WHERE id=?",
                (
                    "pending" if action == "resend" else "accepted",
                    None if action == "resend" else now(),
                    mid,
                ),
            )
        return {"ok": True}

    @app.get("/api/wechat/accounts")
    def accounts() -> dict:
        return service.channel.status()

    @app.post("/api/wechat/accounts", status_code=201)
    def add_account(data: AccountName) -> dict:
        return {"id": service.channel.add(data.label)}

    @app.patch("/api/wechat/accounts/{account_id}")
    def change_account(account_id: str, data: AccountChange) -> dict:
        service.channel.update(account_id, data.label, data.enabled)
        return {"ok": True}

    @app.delete("/api/wechat/accounts/{account_id}")
    def remove_account(account_id: str) -> dict:
        service.channel.remove(account_id)
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/bind", status_code=202)
    def bind(account_id: str) -> dict:
        service.channel.get(account_id)
        return {
            "task_id": service.submit(
                "绑定微信", "wechat:" + account_id, lambda: service.channel.bind(account_id)
            )
        }

    @app.post("/api/wechat/accounts/{account_id}/cancel")
    def cancel_binding(account_id: str) -> dict:
        service.channel.get(account_id).cancel()
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/verify")
    def code(account_id: str, code: Code) -> dict:
        service.channel.get(account_id).verify(code.code)
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/confirm")
    def confirm(account_id: str) -> dict:
        service.channel.get(account_id).confirm()
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/test")
    def send_test(account_id: str) -> dict:
        channel = service.channel.get(account_id)
        if not channel.enabled or not channel.ready:
            raise ValueError("请先确认接收人、建立会话并开启推送")
        state, _ = channel.send("求职雷达 · 这是一条本人主动触发的测试通知。", new_id())
        return {"status": state}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
