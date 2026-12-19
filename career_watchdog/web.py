"""校验本机管理页面的请求并调用应用服务。"""

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError

from . import ai
from .auth import COOKIE, LIFETIME, Auth, Credentials
from .notification import digest_message, render
from .service import Service, error_message
from .settings import ROOT, Input, ModelList, Profile, Settings
from .sources import Rules
from .storage import new_id, now

STATIC = Path(__file__).parent / "static"


class Activation(Input):
    ids: list[str] = Field(min_length=1)
    active: bool = Field(default=True, strict=True)


class EditProfile(Input):
    id: str | None = None
    version: int | None = None
    profile: Profile
    activate: bool = Field(default=False, strict=True)
    accounts: list[str] | None = None


class PushProfiles(Input):
    ids: list[str] = Field(min_length=1)
    period: Literal["today", "week", "month", "quarter", "half_year"]


class RemoveJobs(Input):
    ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(min_length=1, max_length=5000)


class SiteChange(Input):
    job_limit: int | None = Field(default=None, ge=1, le=500, strict=True)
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
    auth = Auth(root)
    public_host = os.getenv("CAREER_WATCHDOG_PUBLIC_HOST", "").lower().strip()
    public_paths = {"/", "/api/health", "/api/auth/state", "/static/login.js", "/static/style.css"}
    login_paths = {"/api/auth/setup", "/api/auth/login"}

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
        path = request.url.path
        proxy = bool(
            public_host
            and host == public_host
            and request.headers.get("x-forwarded-proto") == "https"
        )
        local = host.partition(":")[0] in {"127.0.0.1", "localhost"}
        target = ("https://" if proxy else "http://") + host
        if (
            (not local and not proxy)
            or (origin and origin != target)
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "请从正确的管理页地址访问"}, 403)
        request.state.secure = proxy
        request.state.session = request.cookies.get(COOKIE, "")
        request.state.logged_in = auth.valid(request.state.session)
        if path not in public_paths | login_paths and not request.state.logged_in:
            return JSONResponse({"detail": "请先登录"}, 401)
        if request.method != "GET":
            if path in login_paths:
                valid = request.headers.get("x-login-request") == "1"
            else:
                valid = secrets.compare_digest(
                    request.headers.get("x-career-watchdog-token", "").encode(), token.encode()
                )
            if not valid:
                return JSONResponse({"detail": "请刷新页面后再操作"}, 403)
        if int(request.headers.get("content-length", "0")) > 1024 * 1024:
            return JSONResponse({"detail": "请求内容过大"}, 413)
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
    def index(request: Request):
        return FileResponse(STATIC / ("index.html" if request.state.logged_in else "login.html"))

    @app.get("/api/auth/state")
    def auth_state() -> dict:
        return {"setup": not auth.path.exists()}

    @app.post("/api/auth/setup")
    @app.post("/api/auth/login")
    def login(request: Request, credentials: Credentials) -> JSONResponse:
        session = auth.sign_in(credentials, request.url.path == "/api/auth/setup")
        response = JSONResponse({"ok": True})
        response.set_cookie(
            COOKIE,
            session,
            max_age=LIFETIME,
            httponly=True,
            samesite="strict",
            secure=request.state.secure,
        )
        return response

    @app.post("/api/auth/logout")
    def logout(request: Request) -> JSONResponse:
        auth.logout(request.state.session)
        response = JSONResponse({"ok": True})
        response.delete_cookie(
            COOKIE, httponly=True, samesite="strict", secure=request.state.secure
        )
        return response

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

    @app.get("/api/models")
    def models() -> dict:
        return {"models": [m.model_dump() for m in service.settings.models]}

    @app.put("/api/models")
    def update_models(config: ModelList) -> dict:
        service.update_models(config)
        return {"models": [m.model_dump() for m in service.settings.models]}

    @app.post("/api/settings/reload")
    def reload_settings() -> dict:
        service.reload_settings()
        return {"ok": True}

    @app.post("/api/model/test")
    def test_model(index: int | None = None) -> dict:
        return service.probe(index)

    @app.post("/api/profiles")
    def save(edit: EditProfile):
        return store.save_profile(edit.profile, edit.id, edit.version, edit.activate, edit.accounts)

    @app.post("/api/profiles/activate")
    def activate(ref: Activation):
        store.activate(ref.ids, ref.active)
        return {"ok": True}

    @app.post("/api/profiles/push")
    def push(data: PushProfiles) -> dict:
        return service.push(data.ids, data.period)

    @app.delete("/api/profiles/{pid}")
    def erase(pid: str):
        store.erase(pid)
        return {"ok": True}

    @app.get("/api/sites")
    def sites():
        return store.sites()

    @app.patch("/api/scopes/{scope}")
    def change(scope: int, change: SiteChange):
        store.toggle(scope, change.blocked, change.enabled, change.job_limit)
        if change.blocked:
            for site in store.sites():
                if site["blocked"]:
                    service.cancel(site["id"])
        return store.scope(scope)

    @app.post("/api/check")
    def check(scope: int | None = None):
        return {"tasks": service.check(scope, manual=True)}

    @app.post("/api/check/stop")
    def stop_check(scope: int | None = None) -> dict:
        return {"stopped": service.cancel(scope)}

    @app.get("/api/check/progress")
    def progress() -> dict:
        return {
            "progress": service.progress(),
            "sites": store.sites(),
            "tasks": service.recent_tasks(),
        }

    @app.post("/api/scopes/{scope}/jobs/delete")
    def remove_jobs(scope: int, data: RemoveJobs) -> dict:
        return {"deleted": store.remove_jobs(scope, data.ids)}

    @app.get("/api/scopes/{scope}/jobs")
    def scoped_jobs(
        scope: int,
        search: str = "",
        profile: str = "",
        offset: int = 0,
        limit: int = 20,
        blocked: bool = False,
    ) -> dict:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("请检查每页数量和页码")
        return store.scoped_jobs(scope, search[:100], profile, offset, limit, blocked)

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
        models = ai.candidates(service.settings.models, "adapter")
        if not models:
            raise ValueError("请先启用允许生成来源规则的模型")
        scope = data.scope or service.builder.add(
            data.company or urlsplit(data.url).hostname or "", data.url, data.focus
        )
        site = store.scope(scope)
        return {
            "task_id": service.submit(
                site["company"] + " · 生成与验证",
                site["site_key"],
                lambda: service.builder.generate(scope, data.focus, models),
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
        search: str = "",
        site: str = "",
        offset: int = 0,
        blocked: bool = False,
        recent: bool = False,
    ):
        return store.jobs(search[:100], site, 4 if recent else 40, max(0, offset), blocked)

    @app.get("/api/jobs/{jid}")
    def job(jid: int):
        rows = store.jobs(job_id=jid, blocked=True)
        if not rows:
            raise ValueError("找不到岗位")
        return rows[0]

    @app.get("/api/messages")
    def messages():
        return store.read(
            """SELECT m.id,m.created,m.body,m.status,m.attempts,m.accepted,m.account_id,
            coalesce(a.label,'已移除账号') AS account_label, EXISTS(SELECT 1 FROM eligible_messages e WHERE e.id=m.id) AS enabled
            FROM messages m LEFT JOIN wechat_accounts a ON a.id=m.account_id
            WHERE m.status!='cancelled' ORDER BY m.id DESC LIMIT 100"""
        )

    @app.post("/api/messages/{mid}/{action}")
    def review(mid: int, action: Literal["received", "resend"]):
        with store.open(True) as db:
            if not db.execute(
                """SELECT 1 FROM messages WHERE id=? AND body!='' AND status IN ('unknown','review')
                AND (?='received' OR id IN (SELECT id FROM eligible_messages))""",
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
        account_id = service.channel.add(data.label)
        return start_binding(account_id)

    @app.patch("/api/wechat/accounts/{account_id}")
    def change_account(account_id: str, data: AccountChange) -> dict:
        service.channel.update(account_id, data.label, data.enabled)
        return {"ok": True}

    @app.delete("/api/wechat/accounts/{account_id}")
    def remove_account(account_id: str) -> dict:
        service.channel.remove(account_id)
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/unbind")
    def unbind_account(account_id: str) -> dict:
        store.unbind_account(account_id)
        return {"ok": True}

    def start_binding(account_id: str) -> dict:
        return {
            "id": account_id,
            "task_id": service.submit(
                "绑定微信", "wechat:" + account_id, lambda: service.channel.bind(account_id)
            ),
        }

    @app.post("/api/wechat/accounts/{account_id}/bind", status_code=202)
    def bind(account_id: str) -> dict:
        service.channel.rebind(account_id)
        return start_binding(account_id)

    @app.get("/api/wechat/accounts/{account_id}/binding")
    def binding(account_id: str) -> dict:
        return service.channel.binding(account_id).status()

    @app.post("/api/wechat/accounts/{account_id}/cancel")
    def cancel_binding(account_id: str) -> dict:
        service.channel.binding(account_id).cancel()
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/verify")
    def code(account_id: str, code: Code) -> dict:
        service.channel.binding(account_id).verify(code.code)
        return {"ok": True}

    @app.post("/api/wechat/accounts/{account_id}/test")
    def send_test(account_id: str) -> dict:
        channel = service.channel.get(account_id)
        if not store.read(
            """SELECT 1 FROM wechat_accounts a JOIN profiles p ON a.profile_id=p.id
            WHERE a.id=? AND p.active""",
            (account_id,),
        ):
            raise ValueError("请先将账号绑定至生效画像")
        if not channel.enabled or not channel.ready:
            raise ValueError("请先确认接收人、建立会话并开启推送")
        samples = store.read(
            """SELECT v.payload FROM jobs j JOIN job_versions v
            ON j.id=v.job_id AND j.revision=v.revision JOIN sites s USING(site_key)
            JOIN job_profiles x ON x.job_id=j.id JOIN wechat_accounts a ON a.profile_id=x.profile_id
            WHERE a.id=? AND NOT s.blocked AND EXISTS(
                SELECT 1 FROM sightings WHERE job_id=j.id AND missed<2)
            ORDER BY j.first_seen DESC, j.id DESC LIMIT 1""",
            (account_id,),
        )
        body = "求职雷达 · 这是一条本人主动触发的测试通知。"
        if samples:
            body = digest_message(
                [render(samples[0], service.settings.text_budget_chars - 32)], preview=True
            )
        state, _ = channel.send(body, new_id())
        return {"status": state}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
