"""Nexus application entry point. Run one process per data directory."""
from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import access, backup, business, integrity, intake, intake_bridge, library, mail, sync, research, radar, nas, workflow
from .config import MIB, Settings
from .store import fail, initialize, workspace

log = logging.getLogger("nexus")


def problem(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


def _check_session(request: Request, boss: bool) -> None:
    with workspace(request, boss=boss):
        pass


class RequestPolicy:
    """Reject foreign origins; bound actual body bytes even without Content-Length."""
    def __init__(self, app: ASGIApp, cfg: Settings):
        self.app, self.cfg = app, cfg

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        path = scope["path"]
        host = headers.get("host", "").lower()
        api = path.startswith("/api/")
        trusted = self.cfg.trusted_hosts
        try:
            host_name = urlsplit("//" + host).hostname or ""
        except ValueError:
            host_name = ""
        if (not host_name or not any(host_name == x.strip("[]") for x in trusted)
                or any(c in host for c in "/@\\?#")):
            await problem(400, "服务地址未在允许列表内")(scope, receive, send)
            return
        limit = MIB
        if api and scope["method"] == "POST":
            origin = headers.get("origin", "")
            if (headers.get("x-nexus") != "1" or headers.get("sec-fetch-site") == "cross-site"
                    or (origin and origin.lower() not in (f"https://{host}", f"http://{host}"))):
                await problem(403, "请求来源或安全标识无效")(scope, receive, send)
                return
            expected = "application/json"
            route = path.rstrip("/")
            if route in ("/api/files", "/api/check-file", "/api/backups/import"):
                expected = "multipart/form-data"
                limit = (backup.MAX_IMPORT if route == "/api/backups/import" else self.cfg.max_file_bytes) + MIB
            if route in ("/api/surveys/read", "/api/surveys/confirm", "/api/resources/attach", "/api/resources/read"):
                expected, limit = "multipart/form-data", min(self.cfg.max_file_bytes, research.LIMIT) + MIB
            if route == "/api/intake/upload":
                expected, limit = "multipart/form-data", min(self.cfg.max_file_bytes, intake.MAX_BYTES) + MIB
            if route == "/api/intake/bridge":
                if origin or headers.get("cookie") or headers.get("sec-fetch-site"):
                    await problem(403, "连接器不接受浏览器请求")(scope,receive,send)
                    return
                limit = 18 * MIB
            if route.startswith("/api/sync/") and route.endswith("/chunk"):
                expected, limit = "application/octet-stream", sync.CHUNK_MAX
            if headers.get("content-type", "").partition(";")[0].lower().strip() != expected:
                await problem(415, "请求内容格式不匹配")(scope, receive, send)
                return
            length = headers.get("content-length", "0")
            if not length.isdigit() or len(length) > 16 or int(length) > limit:
                await problem(413, "本次上传超过大小限制")(scope, receive, send)
                return
            if expected != "application/json":
                try:
                    await run_in_threadpool(_check_session, Request(scope), route == "/api/backups/import")
                except HTTPException as exc:
                    await problem(exc.status_code, exc.detail)(scope, receive, send)
                    return
        total = 0

        async def bounded_receive() -> Message:
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > limit:
                fail("本次上传超过大小限制", 413)
            return message

        async def secure_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                added = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"SAMEORIGIN"),
                         (b"referrer-policy", b"same-origin"), (b"cross-origin-resource-policy", b"same-origin")]
                if api:
                    added.append((b"cache-control", b"private, no-store"))
                message["headers"] = list(message.get("headers", [])) + added
            await send(message)

        await self.app(scope, bounded_receive, secure_send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = app.state.cfg
    business.validate_email(cfg.archive_email)
    business.validate_email(cfg.from_email)
    await run_in_threadpool(initialize, cfg)
    await run_in_threadpool(sync.clean_staging, cfg)
    await run_in_threadpool(mail.reconcile, cfg)
    stop = threading.Event()
    worker = None
    if cfg.ai_enabled:
        worker = threading.Thread(target=library.process_queue, args=(cfg, stop), name="nexus-model", daemon=True)
        worker.start()
    try:
        yield
    finally:
        stop.set()
        await run_in_threadpool(app.state.nas.shutdown)
        if worker:
            await run_in_threadpool(worker.join, 1)


def create_app(app_dir: str | Path | None = None) -> FastAPI:
    cfg = Settings.read(app_dir)
    app = FastAPI(title="脉络 Nexus", version="1.3.1", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan, redirect_slashes=False)
    app.state.cfg = cfg
    app.state.limiter = access.LoginLimiter()
    app.state.readings = research.Readings()
    app.state.nas = nas.ArchiveJobs(cfg)
    app.add_middleware(RequestPolicy, cfg=cfg)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return problem(422, "请求字段缺失或格式不正确，请核对输入")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        detail = {"Not Found": "请求地址不存在", "Method Not Allowed": "请求方法不支持"}.get(
            str(exc.detail), str(exc.detail)
        )
        return problem(exc.status_code, detail)

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request, exc):
        detail = "合同编号已存在，请使用其他编号" if "contracts.number" in str(exc) else "数据关联冲突，请刷新后重试"
        return problem(409, detail)

    @app.exception_handler(sqlite3.OperationalError)
    async def database_error(request, exc):
        log.error("SQLite failure (%s)", getattr(exc, "sqlite_errorname", "unknown"))
        return problem(503, "数据库暂时不可用，请稍后重试并检查剩余磁盘空间")

    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        log.error("Request failed (%s)", type(exc).__name__)
        return problem(500, "操作未完成，请联系管理员检查服务日志")

    @app.get("/api/health")
    def health(menu: bool = False):
        status = dict(ok=True, demo=cfg.demo, version="1.3.1", app="nexus")
        if cfg.demo and getattr(app.state, "nas_trial", False):
            status["nas_trial"] = True
        if menu:
            status.update(mail_mode=cfg.mail_mode, ui_ready=(cfg.static / "index.html").is_file())
        return status

    for module in (access, business, library, sync, mail, integrity, backup, intake_bridge, intake, research, radar, nas, workflow):
        app.include_router(module.router)

    @app.get("/{resource:path}")
    def web(resource: str):
        if resource == "api" or resource.startswith("api/") or "\\" in resource or "\x00" in resource:
            fail("请求地址不存在", 404)
        path = (cfg.static / resource).resolve()
        if not path.is_relative_to(cfg.static) or any(part.startswith(".") for part in Path(resource).parts):
            fail("请求地址不存在", 404)
        if path.is_file():
            return FileResponse(path, headers={"Cache-Control": "no-cache"} if path.name == "index.html" else {})
        index = cfg.static / "index.html"
        if not index.is_file() or Path(resource).suffix:
            fail("静态页面未构建或资源不存在", 404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
