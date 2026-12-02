from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Config
from .auth import Auth, REMEMBER_SECONDS, SESSION_SECONDS
from .rpc import RpcError
from .sessions import SessionManager, Conflict

COOKIE = "codex_rc_session"


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(StrictBody):
    password: SecretStr = Field(min_length=1, max_length=512)
    remember: bool = False


class Message(StrictBody):
    text: str = Field(min_length=1, max_length=16000)
    expectedTurnId: str | None = None


class Interrupt(StrictBody):
    expectedTurnId: str = Field(min_length=1, max_length=128)


class Answer(StrictBody):
    choice: str | None = None
    answers: dict[str, list[str]] | None = None


def create_app(config: Config, manager: SessionManager | None = None, *, autostart: bool = True) -> FastAPI:
    manager = manager or SessionManager(config.socket, config.allowlist)
    auth = Auth(config.token, config.session_db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if autostart:
            manager.task = asyncio.create_task(manager.run())
        try:
            yield
        finally:
            if manager.task:
                manager.task.cancel()
                await asyncio.gather(manager.task, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=sorted({urlsplit(o).hostname for o in config.origins}), www_redirect=False)
    app.state.manager = manager

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "POST"):
            return JSONResponse({"detail": "Method not allowed"}, status_code=405)
        if request.method == "POST" and request.headers.get("origin") not in config.origins:
            return JSONResponse({"detail": "Access from an untrusted origin is not allowed."}, status_code=403)
        if request.method == "POST":
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "Invalid body length"}, status_code=400)
            if length < 0 or length > 128 * 1024 or request.headers.get("transfer-encoding"):
                return JSONResponse({"detail": "Request body is too large"}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' " + " ".join(o.replace("https://", "wss://", 1) for o in config.origins) + "; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    def require_auth(request: Request) -> None:
        if not auth.valid(request.cookies.get(COOKIE)):
            raise HTTPException(401, "请先登录。")

    def thread(ident: str):
        try:
            return manager.require(ident)
        except KeyError:
            raise HTTPException(404, "会话不可用或已结束。") from None

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse({"detail": "请求格式不正确。"}, status_code=422)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(RpcError)
    async def rpc_error(request, exc):
        return JSONResponse({"detail": f"Codex 未接受操作（错误码 {exc.code}）。请刷新状态或在原终端核对。"}, status_code=409)

    @app.exception_handler(ConnectionError)
    @app.exception_handler(TimeoutError)
    async def disconnected(request, exc):
        return JSONResponse({"detail": "后台连接异常，操作结果可能未知；请刷新核对，不要重复提交。"}, status_code=503)

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "service": "codex-rc"}

    @app.get("/api/session")
    async def session(request: Request):
        return {"authenticated": auth.valid(request.cookies.get(COOKIE))}

    @app.post("/api/login")
    async def login(body: Login):
        token = auth.login(body.password.get_secret_value(), body.remember)
        res = JSONResponse({"authenticated": True})
        res.set_cookie(COOKIE, token, max_age=REMEMBER_SECONDS if body.remember else SESSION_SECONDS, secure=True, httponly=True, samesite="strict", path="/")
        return res

    @app.post("/api/logout")
    async def logout(request: Request):
        auth.logout(request.cookies.get(COOKIE))
        res = JSONResponse({"authenticated": False})
        res.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return res

    @app.get("/api/state")
    async def state(request: Request):
        require_auth(request)
        return manager.state()

    @app.post("/api/scan")
    async def scan(request: Request):
        require_auth(request)
        return await manager.scan()

    @app.get("/api/saved-threads")
    async def saved_threads(request: Request, cursor: str | None = Query(default=None, max_length=8192),
                            search: str = Query(default="", max_length=200)):
        require_auth(request)
        return await manager.saved_threads(cursor, search)

    @app.post("/api/saved-threads/{ident}/resume")
    async def resume_saved(ident: str, request: Request):
        require_auth(request)
        try:
            return await manager.resume_saved(ident)
        except KeyError:
            raise HTTPException(404, "历史会话不可用、不属于当前账户或不在授权范围内。") from None

    @app.get("/api/threads/{ident}")
    async def detail(ident: str, request: Request):
        require_auth(request)
        return thread(ident).detail()

    @app.get("/api/threads/{ident}/requests")
    async def requests(ident: str, request: Request):
        require_auth(request)
        state = thread(ident)
        return {"pending": state.public_pending(), "needsAttention": state.summary()["needsAttention"]}

    @app.get("/api/threads/{ident}/history")
    async def history(ident: str, request: Request, cursor: str | None = Query(default=None, max_length=8192)):
        require_auth(request)
        thread(ident)
        return await manager.history(ident, cursor)

    @app.post("/api/threads/{ident}/message")
    async def message(ident: str, body: Message, request: Request):
        require_auth(request)
        thread(ident)
        if not body.text.strip():
            raise HTTPException(400, "请输入消息。")
        return await manager.send_message(ident, body.text, body.expectedTurnId)

    @app.post("/api/threads/{ident}/interrupt")
    async def interrupt(ident: str, body: Interrupt, request: Request):
        require_auth(request)
        thread(ident)
        await manager.interrupt(ident, body.expectedTurnId)
        return {"accepted": True}

    @app.post("/api/threads/{ident}/requests/{key}/answer")
    async def answer(ident: str, key: str, body: Answer, request: Request):
        require_auth(request)
        thread(ident)
        await manager.answer(ident, key, body.choice, body.answers)
        return {"accepted": True}

    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        token = ws.cookies.get(COOKIE)
        if ws.headers.get("origin") not in config.origins or not auth.valid(token):
            await ws.close(code=1008)
            return
        await ws.accept()
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        manager.watchers.add(queue)
        queue.put_nowait(manager.revision)
        receive = asyncio.create_task(ws.receive())
        try:
            while auth.valid(token):
                changed = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait({receive, changed}, timeout=15, return_when=asyncio.FIRST_COMPLETED)
                if receive in done:
                    changed.cancel()
                    await asyncio.gather(changed, return_exceptions=True)
                    break  # event stream is server-to-client only
                if changed not in done:
                    changed.cancel()
                    await asyncio.gather(changed, return_exceptions=True)
                if not auth.valid(token):
                    break
                await ws.send_json({"type": "changed", "revision": manager.revision})
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            receive.cancel()
            await asyncio.gather(receive, return_exceptions=True)
            manager.watchers.discard(queue)
            try:
                await ws.close()
            except (WebSocketDisconnect, RuntimeError, OSError):
                pass

    if (config.frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=config.frontend / "assets"), name="assets")

    @app.get("/")
    async def index():
        if not (config.frontend / "index.html").is_file():
            return JSONResponse({"detail": "Build the frontend first: npm --prefix frontend run build"}, status_code=503)
        return FileResponse(config.frontend / "index.html")

    return app
