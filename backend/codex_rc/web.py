from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from time import time
from typing import Literal, TYPE_CHECKING
from uuid import uuid4
from urllib.parse import urlsplit

from .http_contract import declare_contract, SessionRequired, UnknownReplay
from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection

from .config import Config
from .passwords import trusted_bootstrap_listener
from .ssh_transport import PrivateWebListener
from .auth import Auth, Identity, ROLES, REMEMBER_SECONDS, SESSION_SECONDS

if TYPE_CHECKING:
    from .combined import SharedLogin
from .operations import Operations
from .lifecycle import Lifecycle
from .usage import Usage
from .preferences import Preferences, PreferenceWrite, PreferencesResponse
from .prompt_library import PromptLibraryView, PromptRevisionConflict, read_prompts, write_prompts
from .events import state_event
from .monitor import EventHealth, observe_runtime
from .queue import NativeQueue
from .history_search import HistorySearch
from .advanced_lifecycle import AdvancedLifecycle
from .notifications import Push, Subscription
from .workspaces import Workspaces
from .attachments import image_inputs
from .static_assets import PublicAssets
from .schemas import (
    StateResponse,
    ThreadDetail,
    TranscriptPage,
    ActivityPage,
    SavedPage,
    MessageTimeResponse,
    OperationResponse,
    ErrorResponse,
    HistorySearchPage,
    WorkspaceCatalog,
    ResumeResponse,
    AcceptedResponse,
    AccountResponse,
    AuthResponse,
    PasswordChangeBody,
    CapabilitiesResponse,
    ChildrenResponse,
    DevicesResponse,
    DiagnosticsResponse,
    GoalResponse,
    HealthResponse,
    InteractionsResponse,
    ItemContentResponse,
    LimitsResponse,
    ModelsResponse,
    PermissionProfilesResponse,
    OperationStatus,
    PairingResponse,
    PushStatusResponse,
    QueueResponse,
    ScanResponse,
    SessionResponse,
    SettingsResponse,
    UsageResponse,
)
from .domain import TRANSCRIPT_PAGE_SIZE, TRANSCRIPT_MAX_PAGE_SIZE
from . import __version__
from .rpc import RpcError
from .sessions import SessionManager, Conflict, UncertainOperation

COOKIE = "codex_rc_session"


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(StrictBody):
    username: str | None = Field(default=None, min_length=1, max_length=40)
    password: SecretStr = Field(min_length=1, max_length=512)
    remember: bool = False
    label: str = Field(default="Browser", max_length=80)


class Pairing(StrictBody):
    role: str = Field(pattern="^(read|message|interactive)$")
    label: str = Field(min_length=1, max_length=80)


class Redeem(StrictBody):
    code: SecretStr = Field(min_length=1, max_length=128)
    remember: bool = True


class OperationBody(StrictBody):
    operationId: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class LifecycleOperationBody(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)


class LifecycleBody(LifecycleOperationBody):
    archived: bool = False
    name: str | None = Field(default=None, min_length=1, max_length=120)
    confirmId: str | None = Field(default=None, max_length=128)


class SettingsBody(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)
    permissions: str | None = Field(default=None, min_length=1, max_length=150)
    model: str | None = Field(default=None, min_length=1, max_length=150)
    effort: str | None = Field(default=None, min_length=1, max_length=80)
    serviceTier: str | None = Field(default=None, max_length=80)


class QueueBody(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)
    text: str | None = Field(default=None, min_length=1, max_length=16000)
    itemId: str | None = Field(default=None, max_length=128)
    order: list[str] | None = Field(default=None, max_length=500)
    expectedSnapshot: str | None = Field(default=None, min_length=32, max_length=32, pattern="^[0-9a-f]{32}$")


class SearchBody(StrictBody):
    query: str = Field(min_length=1, max_length=300)
    cursor: str | None = Field(default=None, max_length=16384)


class ForkBody(OperationBody):
    turnId: str = Field(min_length=1, max_length=128)


class CreateThread(LifecycleOperationBody):
    workspaceId: str = Field(min_length=1, max_length=128)


class Message(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=16000)
    expectedTurnId: str | None = None
    images: list[str] = Field(default_factory=list, max_length=2)


class Interrupt(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)
    expectedTurnId: str = Field(min_length=1, max_length=128)


class Answer(OperationBody):
    connectionEpoch: str | None = Field(default=None, min_length=1, max_length=128)
    choice: str | None = None
    answers: dict[str, list[str]] | None = None


def create_app(
    config: Config,
    manager: SessionManager | None = None,
    *,
    autostart: bool = True,
    ssh_listener: PrivateWebListener | None = None,
    combined: bool = False,
    shared_login: SharedLogin | None = None,
    operational_metrics: bool = False,
) -> FastAPI:
    if config.auth_mode not in {"token", "password", "ssh"}:
        raise ValueError("Unknown authentication mode.")
    if config.auth_mode == "ssh" and (ssh_listener is None or ssh_listener.path != config.ssh_web_socket):
        raise ValueError("SSH-only mode requires its private Unix Web listener; TCP is not allowed.")
    from .recovery import require_released

    require_released(config.session_db)
    manager = manager or SessionManager(config.socket, config.allowlist)
    auth = Auth(
        config.token,
        config.session_db,
        mode=config.auth_mode,
        account=config.local_account,
        audit_policy=config.audit_policy,
    )
    login_slots = asyncio.Semaphore(2)
    if config.auth_mode == "ssh" and ssh_listener:
        auth.ssh_principal = lambda: ssh_listener.principal(config.socket)
    operations = Operations(auth)
    lifecycle = Lifecycle(manager)
    native_queue = NativeQueue(manager)
    history_search = HistorySearch(manager)
    advanced = AdvancedLifecycle(manager)  # Runtime gate stays closed until dedicated real validation.
    workspaces = Workspaces(manager, config.workspaces)
    usage = Usage(manager)
    preferences = Preferences(auth, manager, usage)
    push = Push(
        auth,
        manager,
        config.push_contact,
        linked_device_active=shared_login.device_active if shared_login else None,
    )
    manager.on_thread_deleted = preferences.remove_thread
    manager.on_resolved = operations.confirmed_interaction
    manager.on_disconnect = operations.disconnected
    history_requests: dict[str, int] = {}
    device_watchers: dict[str, int] = {}
    event_health = EventHealth()

    def operational_counts():
        ready = manager.connected and manager.synchronized
        return {
            **event_health.summary(),
            "onlineTargets": int(ready),
            "connectingTargets": int(manager.connected and not manager.synchronized),
            "degradedTargets": int(not manager.connected),
        }

    @asynccontextmanager
    async def history_slot(identity: Identity):
        device = identity.device_id
        if history_requests.get(device, 0) >= 2 or sum(history_requests.values()) >= 8:
            raise HTTPException(429, "历史读取请求过多，请稍后重试。")
        history_requests[device] = history_requests.get(device, 0) + 1
        try:
            async with asyncio.timeout(20):
                yield
        finally:
            if history_requests[device] == 1:
                history_requests.pop(device)
            else:
                history_requests[device] -= 1

    @asynccontextmanager
    async def read_slot(identity: Identity, ident: str):
        if not manager.allowed(ident):
            raise HTTPException(404, "会话不在授权范围内。")
        async with history_slot(identity):
            try:
                yield
            except KeyError:
                raise HTTPException(404, "会话或内容不可用、不属于当前账户或不在授权范围内。") from None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        push_task = None
        if autostart:
            manager.task = asyncio.create_task(manager.run())
            if push.vapid:
                push_task = asyncio.create_task(push.run())
        metrics_task = (
            asyncio.create_task(observe_runtime(config.session_db, "local", operational_counts))
            if operational_metrics and config.session_db
            else None
        )
        try:
            yield
        finally:
            if metrics_task:
                metrics_task.cancel()
                await asyncio.gather(metrics_task, return_exceptions=True)
            if push_task:
                push_task.cancel()
                await asyncio.gather(push_task, return_exceptions=True)
            if manager.task:
                manager.task.cancel()
                await asyncio.gather(manager.task, return_exceptions=True)
            auth.close()

    app = FastAPI(
        title="Codex RC",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        responses={
            status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 405, 409, 413, 422, 429, 503)
        },
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=sorted({urlsplit(o).hostname for o in config.origins}),
        www_redirect=False,
    )
    app.state.manager = manager
    app.state.auth = auth

    def protect(response, *, allow_public_cache=False):
        if allow_public_cache:
            response.headers.setdefault("Cache-Control", "no-store")
        else:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        if config.hsts_seconds:
            response.headers["Strict-Transport-Security"] = f"max-age={config.hsts_seconds}"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' "
            + " ".join(o.replace("https://", "wss://", 1) for o in config.origins)
            + "; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    def reject(status: int, detail: str):
        return protect(
            JSONResponse(
                {"detail": detail, "code": f"HTTP_{status}", "requestId": str(uuid4())}, status_code=status
            )
        )

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if config.auth_mode == "ssh" and (ssh_listener is None or not ssh_listener.matches(request.scope)):
            return reject(403, "SSH-only mode requires the private SSH transport.")
        if request.method not in ("GET", "HEAD", "POST", "PATCH", "DELETE") and not (
            request.method == "PUT" and request.url.path == "/api/v1/prompts"
        ):
            return reject(405, "Method not allowed")
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") not in config.origins:
            return reject(403, "Access from an untrusted origin is not allowed.")
        if request.method not in ("GET", "HEAD"):
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                return reject(400, "Invalid body length")
            max_body = 3 * 1024 * 1024 if request.url.path.endswith(("/message", "/messages")) else 128 * 1024
            if length < 0 or length > max_body or request.headers.get("transfer-encoding"):
                return reject(413, "Request body is too large")
        return protect(
            await call_next(request),
            allow_public_cache=request.method in {"GET", "HEAD"} and request.url.path.startswith("/assets/"),
        )

    def request_identity(connection: HTTPConnection) -> Identity | None:
        if shared_login and shared_login.cookie in connection.cookies:
            identity = shared_login.identity(connection.cookies.get(shared_login.cookie))
            if identity and connection.headers.get("x-rc-device", identity.device_id) == identity.device_id:
                return identity
            return None
        return auth.identity(connection.cookies.get(COOKIE))

    def password_change_required(identity: Identity) -> bool:
        return identity.auth_method != "central" and auth.must_change_password

    def require_auth(request: Request, permission: str = "read") -> Identity:
        identity = request_identity(request)
        if identity is None or request.headers.get("x-rc-device", identity.device_id) != identity.device_id:
            raise SessionRequired()
        auth.limit(identity)
        if password_change_required(identity):
            raise HTTPException(403, "请先修改初始密码。")
        if not identity.permits(permission):
            raise HTTPException(403, "当前设备没有此操作权限。")
        return identity

    def lifecycle_guard(request: Request, body: LifecycleOperationBody, permission: str):
        identity = require_auth(request, permission)
        if body.connectionEpoch is None:
            return {}

        def claim():
            current = request_identity(request)
            if (
                not manager.connected
                or not manager.synchronized
                or manager.epoch != body.connectionEpoch
                or current is None
                or current.device_id != identity.device_id
                or not current.permits(permission)
                or password_change_required(current)
            ):
                raise Conflict("会话连接或身份已变化，请刷新。")

        claim()
        return {"before_send": claim}

    async def execute(
        request: Request, body: OperationBody, action: str, permission: str, perform, *, pending: bool = False
    ):
        identity = require_auth(request, permission)
        ident, previous = operations.begin(
            identity, body.operationId, action, body.model_dump(exclude_unset=True, exclude={"operationId"})
        )
        request.state.operation_id = ident
        if previous:
            if previous in ("confirmed", "awaiting_confirmation"):
                return {"accepted": True, **operations.get(identity, ident)}
            if previous == "unknown":
                raise UnknownReplay()
            raise HTTPException(409, "操作已提交或结果未知，请查询操作状态，不要重复提交。")
        try:
            resource = await perform(ident)
        except (ConnectionError, TimeoutError, UncertainOperation, asyncio.CancelledError):
            operations.update(ident, "unknown")
            raise
        except (Conflict, RpcError, HTTPException, KeyError):
            operations.update(ident, "rejected")
            raise
        except Exception:
            operations.update(ident, "unknown")
            raise
        operations.update(
            ident,
            "awaiting_confirmation" if pending else "confirmed",
            resource if isinstance(resource, str) else None,
        )
        result = operations.get(identity, ident)
        if result["state"] == "unknown":
            raise UncertainOperation("操作结果未知。")
        return {"accepted": True, **result}

    def thread(ident: str):
        try:
            return manager.require(ident)
        except KeyError:
            raise HTTPException(404, "会话不可用或已结束。") from None

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return JSONResponse(
            {
                "detail": exc.detail if isinstance(exc.detail, str) else "请求失败。",
                "code": getattr(exc, "code", f"HTTP_{exc.status_code}"),
                **(
                    {"operationId": request.state.operation_id}
                    if hasattr(request.state, "operation_id")
                    else {}
                ),
                "requestId": str(uuid4()),
            },
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse(
            {"detail": "请求格式不正确。", "code": "INVALID_REQUEST", "requestId": str(uuid4())},
            status_code=422,
        )

    @app.exception_handler(PromptRevisionConflict)
    async def prompt_conflict(request, exc):
        return await http_error(request, HTTPException(409, str(exc)))

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse(
            {"detail": str(exc), "code": "CONFLICT", "requestId": str(uuid4())}, status_code=409
        )

    @app.exception_handler(RpcError)
    async def rpc_error(request, exc):
        action = "暂时无法读取会话信息" if request.method in {"GET", "HEAD"} else "未接受操作"
        return JSONResponse(
            {
                "detail": f"Codex {action}（错误码 {exc.code}）。请刷新状态或在原终端核对。",
                "code": "CODEX_REJECTED",
                "requestId": str(uuid4()),
            },
            status_code=409,
        )

    @app.exception_handler(ConnectionError)
    @app.exception_handler(TimeoutError)
    async def disconnected(request, exc):
        return JSONResponse(
            {
                "detail": "后台连接异常，操作结果可能未知；请刷新核对，不要重复提交。",
                "code": "RESULT_UNKNOWN",
                **(
                    {"operationId": request.state.operation_id}
                    if hasattr(request.state, "operation_id")
                    else {}
                ),
                "requestId": str(uuid4()),
            },
            status_code=503,
        )

    @app.get("/api/deployment", include_in_schema=False)
    async def deployment():
        marker = {"mode": "local", "apiVersion": 1, "stage": "stable-local"}
        if combined:
            return {
                **marker,
                "modes": ["local", "central"],
                **({"sharedLogin": True} if shared_login else {}),
            }
        return marker

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "service": "codex-rc"}

    @app.get("/api/v1/health/live", response_model=HealthResponse)
    async def live():
        return {"status": "ok"}

    @app.get(
        "/api/v1/health/ready", response_model=HealthResponse, responses={503: {"model": HealthResponse}}
    )
    async def ready():
        return JSONResponse(
            {"status": "ready" if manager.connected and manager.synchronized else "unavailable"},
            status_code=200 if manager.connected and manager.synchronized else 503,
        )

    @app.get("/api/v1/diagnostics", response_model=DiagnosticsResponse)
    async def diagnostics(request: Request):
        require_auth(request, "devices")
        return {
            "version": __version__,
            "connected": manager.connected,
            "synchronized": manager.synchronized,
            "epoch": manager.epoch,
            "revision": manager.revision,
            "threads": len(manager.states),
        }

    @app.get("/api/v1/auth/session", response_model=SessionResponse, response_model_exclude_unset=True)
    @app.get("/api/session")
    async def session(request: Request):
        identity = request_identity(request)
        must_change = identity is not None and password_change_required(identity)
        return {
            "authenticated": identity is not None,
            "authMode": config.auth_mode,
            **(
                {
                    "deviceId": identity.device_id,
                    "username": identity.username
                    or (
                        auth.account.username
                        if config.auth_mode == "password" and auth.account
                        else identity.unix_user
                    ),
                    "role": identity.role,
                    "authMethod": identity.auth_method,
                    "linuxUid": identity.unix_uid,
                    "linuxUser": identity.unix_user,
                    "mustChangePassword": must_change,
                    "permissions": [] if must_change else sorted(ROLES[identity.role]),
                }
                if identity
                else {}
            ),
        }

    @app.post("/api/v1/auth/ssh", response_model=AuthResponse)
    async def ssh_session(body: StrictBody, request: Request):
        # This API is not an SSH credential verifier. It only initializes a
        # browser session on the already authenticated, same-user private socket.
        if config.auth_mode != "ssh" or ssh_listener is None or not ssh_listener.matches(request.scope):
            raise HTTPException(403, "仅 SSH 私有通道可初始化此登录。")
        if auth.identity(request.cookies.get(COOKIE)) is not None:
            return {"authenticated": True}
        token = auth.issue_ssh()
        response = JSONResponse({"authenticated": True})
        response.set_cookie(
            COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="strict", path="/"
        )
        return response

    @app.post("/api/v1/auth/login", response_model=AuthResponse)
    @app.post("/api/login")
    async def login(body: Login, request: Request):
        if config.auth_mode == "password":
            if (
                auth.must_change_password
                and auth.account.username == "admin"
                and body.password.get_secret_value() == "admin"
                and not trusted_bootstrap_listener(request, config)
            ):
                raise HTTPException(403, "请在直连可信局域网完成初始密码设置。")
            async with login_slots:
                token = await asyncio.to_thread(
                    auth.login,
                    body.password.get_secret_value(),
                    body.remember,
                    body.label,
                    username=body.username,
                )
        else:
            token = auth.login(body.password.get_secret_value(), body.remember, body.label)
        res = JSONResponse({"authenticated": True})
        res.set_cookie(
            COOKIE,
            token,
            max_age=REMEMBER_SECONDS if body.remember else None,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        # A scoped logout leaves the revoked HttpOnly cookie untouched so a delayed
        # response cannot erase a newer login. An explicit Local login may retire it.
        if shared_login and shared_login.cookie in request.cookies:
            if shared_login.auth.identity(request.cookies[shared_login.cookie]) is None:
                res.delete_cookie(shared_login.cookie, secure=True, httponly=True, samesite="strict")
        return res

    @app.post("/api/v1/auth/password", response_model=AuthResponse)
    async def change_password(body: PasswordChangeBody, request: Request):
        identity = request_identity(request)
        if not identity:
            raise SessionRequired()
        if identity.auth_method == "central":
            raise HTTPException(403, "请通过 Central 账号修改密码。")
        auth.limit(identity)
        if config.auth_mode != "password" or config.local_account_path is None:
            raise HTTPException(403, "当前登录方式不可修改密码。")
        if (
            auth.must_change_password
            and auth.account.username == "admin"
            and body.currentPassword.get_secret_value() == "admin"
            and not trusted_bootstrap_listener(request, config)
        ):
            raise HTTPException(403, "请在直连可信局域网完成初始密码设置。")
        async with login_slots:
            token = await asyncio.to_thread(
                auth.change_password,
                identity,
                body.currentPassword.get_secret_value(),
                body.newPassword.get_secret_value(),
                body.remember,
                config.local_account_path,
                request.cookies.get(COOKIE),
            )
        res = JSONResponse({"authenticated": True})
        res.set_cookie(
            COOKIE,
            token,
            max_age=REMEMBER_SECONDS if body.remember else None,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return res

    @app.post("/api/v1/devices/pairings", response_model=PairingResponse)
    async def pair(body: Pairing, request: Request):
        identity = require_auth(request, "devices")
        return {"code": auth.create_pairing(identity, body.role, body.label), "expiresIn": 300}

    @app.post("/api/v1/auth/pair", response_model=AuthResponse)
    async def redeem(body: Redeem):
        token = auth.redeem(body.code.get_secret_value(), body.remember)
        res = JSONResponse({"authenticated": True})
        res.set_cookie(
            COOKIE,
            token,
            max_age=REMEMBER_SECONDS if body.remember else None,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return res

    @app.get("/api/v1/devices", response_model=DevicesResponse)
    async def devices(request: Request):
        identity = require_auth(request, "devices")
        items = auth.devices()
        if identity.auth_method == "central":
            items.insert(
                0,
                {
                    "id": identity.device_id,
                    "label": "Central 登录",
                    "role": identity.role,
                    "authMethod": identity.auth_method,
                    "createdAt": time(),
                },
            )
        return {"currentDeviceId": identity.device_id, "items": items}

    @app.delete("/api/v1/devices/{device}", response_model=AcceptedResponse)
    async def revoke(device: str, request: Request):
        identity = require_auth(request, "devices")
        if shared_login and device.startswith(shared_login.device_prefix):
            raise HTTPException(403, "请在 Central 管理此设备。")
        auth.revoke(device, identity.device_id)
        push.revoke(device)
        manager.changed()
        return {"accepted": True}

    @app.get("/api/v1/operations/{operation_id}", response_model=OperationStatus)
    async def operation(operation_id: str, request: Request):
        return operations.get(require_auth(request), operation_id)

    @app.post("/api/v1/auth/logout", response_model=AuthResponse)
    @app.post("/api/logout")
    async def logout(
        request: Request,
        expected: str | None = Header(
            None,
            alias="X-RC-Device",
            description="Expected browser device ID for a scoped logout. A scoped response does not replace browser cookies.",
        ),
    ):
        identity = request_identity(request)
        if expected is not None and (identity is None or identity.device_id != expected):
            raise SessionRequired("登录身份已变化，请核对。")
        res = JSONResponse({"authenticated": False})
        linked = identity and shared_login and identity.auth_method == "central"
        if identity:
            push.revoke(identity.device_id)
        if linked:
            shared_login.logout(request.cookies.get(shared_login.cookie), identity)
            if expected is None:
                res.delete_cookie(shared_login.cookie, secure=True, httponly=True, samesite="strict")
        if not linked or expected is None:
            auth.logout(request.cookies.get(COOKIE))
        manager.changed()
        if expected is None:
            res.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return res

    @app.get("/api/v1/push", response_model=PushStatusResponse)
    async def push_status(request: Request):
        return push.status(require_auth(request))

    @app.post("/api/v1/push", response_model=PushStatusResponse)
    async def push_subscribe(body: Subscription, request: Request):
        identity = require_auth(request)
        try:
            return push.subscribe(identity, body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.delete("/api/v1/push", response_model=AcceptedResponse)
    async def push_unsubscribe(request: Request):
        push.revoke(require_auth(request).device_id)
        return {"accepted": True}

    def prompt_scope(request: Request) -> str:
        identity = require_auth(request, "manage")
        if auth.mode == "password" and auth.account:
            return "password:" + auth.account.username
        if auth.mode == "ssh":
            if identity.unix_uid is None:
                raise HTTPException(403, "本机身份无法核验。")
            return "ssh:" + str(identity.unix_uid)
        return "token:owner"

    @app.get("/api/v1/prompts", response_model=PromptLibraryView)
    async def get_prompts(request: Request):
        scope = prompt_scope(request)
        with auth.db() as conn:
            return read_prompts(conn, scope)

    @app.put("/api/v1/prompts", response_model=PromptLibraryView)
    async def put_prompts(body: PromptLibraryView, request: Request):
        scope = prompt_scope(request)
        with auth.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return write_prompts(conn, scope, body)

    @app.get("/api/v1/preferences", response_model=PreferencesResponse)
    async def read_preferences(request: Request):
        identity = require_auth(request)
        result = await preferences.read()
        result["writable"] = identity.permits("manage") and not manager.allowlist
        return result

    @app.patch("/api/v1/preferences", response_model=PreferencesResponse)
    async def write_preferences(body: PreferenceWrite, request: Request):
        require_auth(request, "manage")
        return await preferences.write(body)

    @app.get("/api/v1/capabilities", response_model=CapabilitiesResponse)
    async def capabilities(request: Request):
        identity = require_auth(request)
        return {
            "version": __version__,
            "protocolTarget": "0.173.0",
            "advancedLifecycle": advanced.availability(),
            "permissions": sorted(ROLES[identity.role]),
            "connected": manager.connected and manager.synchronized,
        }

    @app.get("/api/v1/state", response_model=StateResponse)
    @app.get("/api/state", response_model=StateResponse)
    async def state(request: Request):
        require_auth(request)
        return manager.state()

    @app.post("/api/v1/threads/scan", response_model=ScanResponse)
    @app.post("/api/scan")
    async def scan(request: Request):
        require_auth(request)
        return await manager.scan()

    @app.get("/api/v1/workspaces", response_model=WorkspaceCatalog)
    async def workspace_list(request: Request):
        identity = require_auth(request, "manage")
        async with history_slot(identity):
            return await workspaces.catalog()

    @app.post("/api/v1/threads", response_model=OperationResponse)
    async def create_thread(body: CreateThread, request: Request):
        guard = lifecycle_guard(request, body, "manage")
        return await execute(
            request, body, "thread.create", "manage", lambda op: workspaces.start(body.workspaceId, **guard)
        )

    @app.get("/api/v1/threads/{ident}/children", response_model=ChildrenResponse)
    async def children(ident: str, request: Request):
        require_auth(request)
        thread(ident)
        return await workspaces.children(ident)

    @app.get("/api/v1/threads/{ident}/goal", response_model=GoalResponse, response_model_exclude_unset=True)
    async def goal(ident: str, request: Request):
        require_auth(request)
        thread(ident)
        return await workspaces.goal(ident)

    @app.get("/api/v1/threads", response_model=SavedPage)
    async def catalog(
        request: Request,
        kind: str = Query(default="loaded", pattern="^(loaded|history|archived|catalog)$"),
        cursor: str | None = Query(default=None, max_length=8192),
        search: str = Query(default="", max_length=200),
    ):
        identity = require_auth(request)
        if kind == "loaded":
            return {"threads": manager.state()["threads"], "nextCursor": None}
        async with history_slot(identity):
            return await manager.saved_threads(
                cursor, search, archived=kind == "archived", catalog=kind == "catalog"
            )

    @app.get("/api/v1/saved-threads", response_model=SavedPage)
    @app.get("/api/saved-threads", response_model=SavedPage)
    async def saved_threads(
        request: Request,
        cursor: str | None = Query(default=None, max_length=8192),
        search: str = Query(default="", max_length=200),
    ):
        require_auth(request)
        return await manager.saved_threads(cursor, search)

    @app.get("/api/v1/threads/{ident}/message-time", response_model=MessageTimeResponse)
    async def thread_message_time(ident: str, request: Request, archived: bool = False):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.last_message_time(ident, archived=archived)

    @app.post("/api/v1/threads/{ident}/resume", response_model=ResumeResponse)
    @app.post("/api/saved-threads/{ident}/resume")
    async def resume_saved(ident: str, body: LifecycleOperationBody, request: Request):
        guard = lifecycle_guard(request, body, "manage")
        restored = {}

        async def perform(op):
            try:
                restored.update(await manager.resume_saved(ident, **guard))
                return ident
            except KeyError:
                raise HTTPException(404, "历史会话不可用、不属于当前账户或不在授权范围内。") from None

        result = await execute(request, body, "resume:" + ident, "manage", perform)
        if "thread" not in restored:
            restored["thread"] = thread(ident).summary()
        return result | restored

    async def lifecycle_operation(ident: str, action: str, body: LifecycleBody, request: Request):
        permission = "delete" if action == "delete" else "manage"
        guard = lifecycle_guard(request, body, permission)
        if action == "delete" and body.confirmId != ident:
            raise HTTPException(422, "永久删除需要确认原会话 ID。")
        if action == "rename" and not (body.name or "").strip():
            raise HTTPException(422, "请输入会话名称。")

        async def perform(op):
            try:
                await lifecycle.change(
                    ident,
                    action,
                    archived=body.archived,
                    name=body.name.strip() if body.name else None,
                    **guard,
                )
            except KeyError:
                raise HTTPException(404, "会话不可用。") from None

        return await execute(request, body, action + ":" + ident, permission, perform)

    @app.patch("/api/v1/threads/{ident}", response_model=OperationResponse)
    async def rename(ident: str, body: LifecycleBody, request: Request):
        return await lifecycle_operation(ident, "rename", body, request)

    @app.post("/api/v1/threads/{ident}/archive", response_model=OperationResponse)
    async def archive(ident: str, body: LifecycleBody, request: Request):
        if body.archived:
            raise HTTPException(422, "会话已归档。")
        return await lifecycle_operation(ident, "archive", body, request)

    @app.post("/api/v1/threads/{ident}/unarchive", response_model=OperationResponse)
    async def unarchive(ident: str, body: LifecycleBody, request: Request):
        if not body.archived:
            raise HTTPException(422, "请选择已归档会话。")
        return await lifecycle_operation(ident, "unarchive", body, request)

    @app.delete("/api/v1/threads/{ident}", response_model=OperationResponse)
    async def delete(ident: str, body: LifecycleBody, request: Request):
        return await lifecycle_operation(ident, "delete", body, request)

    @app.get("/api/v1/threads/{ident}/turns/{turn_id}/items", response_model=ActivityPage)
    async def earlier_items(
        ident: str,
        turn_id: str,
        request: Request,
        anchor: str | None = Query(default=None, max_length=128),
        cursor: str | None = Query(default=None, max_length=8192),
    ):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.earlier_items(ident, turn_id, anchor, cursor)

    @app.get("/api/v1/threads/{ident}/items/{item_id}", response_model=ItemContentResponse)
    async def item_content(
        ident: str,
        item_id: str,
        request: Request,
        turnId: str = Query(min_length=1, max_length=128),
        field: str = Query(default="text", pattern="^(text|output)$"),
        offset: int = Query(default=0, ge=0, le=10000000),
        archived: bool = False,
    ):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.item_content(ident, turnId, item_id, field, offset, archived=archived)

    @app.get("/api/v1/threads/{ident}/queue", response_model=QueueResponse, response_model_exclude_unset=True)
    async def list_queue(ident: str, request: Request):
        identity = require_auth(request)
        thread(ident)
        async with history_slot(identity):
            return await native_queue.list(ident)

    async def queue_change(ident, action, body, request, item_id=None):
        identity = require_auth(request, "message")
        thread(ident)
        if action == "reorder" and body.order is None:
            raise HTTPException(422, "缺少队列顺序。")

        def claim():
            current = request_identity(request)
            if (
                manager.epoch != body.connectionEpoch
                or current is None
                or current.device_id != identity.device_id
                or not current.permits("message")
                or password_change_required(current)
            ):
                raise Conflict("会话连接或身份已变化，请刷新。")

        async def change(op):
            guard = {"before_send": claim} if body.connectionEpoch is not None else {}
            if guard:
                claim()
            await native_queue.change(
                ident,
                action,
                op,
                text=body.text,
                item_id=item_id or body.itemId,
                order=body.order,
                expected_snapshot=body.expectedSnapshot,
                **guard,
            )

        return await execute(request, body, f"queue.{action}:{ident}:{item_id or ''}", "message", change)

    @app.post("/api/v1/threads/{ident}/queue", response_model=OperationResponse)
    async def queue_add(ident: str, body: QueueBody, request: Request):
        return await queue_change(ident, "add", body, request)

    @app.post("/api/v1/threads/{ident}/queue/reorder", response_model=OperationResponse)
    async def queue_reorder(ident: str, body: QueueBody, request: Request):
        return await queue_change(ident, "reorder", body, request)

    @app.post("/api/v1/threads/{ident}/queue/start", response_model=OperationResponse)
    async def queue_start(ident: str, body: QueueBody, request: Request):
        return await queue_change(ident, "start", body, request)

    @app.patch("/api/v1/threads/{ident}/queue/{item_id}", response_model=OperationResponse)
    async def queue_update(ident: str, item_id: str, body: QueueBody, request: Request):
        return await queue_change(ident, "update", body, request, item_id)

    @app.delete("/api/v1/threads/{ident}/queue/{item_id}", response_model=OperationResponse)
    async def queue_delete(ident: str, item_id: str, body: QueueBody, request: Request):
        return await queue_change(ident, "delete", body, request, item_id)

    @app.get(
        "/api/v1/threads/{ident}/models", response_model=ModelsResponse, response_model_exclude_unset=True
    )
    async def models(ident: str, request: Request):
        require_auth(request)
        thread(ident)
        return await usage.models(ident)

    @app.get("/api/v1/threads/{ident}/permission-profiles", response_model=PermissionProfilesResponse)
    async def permission_profiles(ident: str, request: Request):
        require_auth(request, "model")
        thread(ident)
        return await usage.permission_profiles(ident)

    @app.get("/api/v1/threads/{ident}/settings", response_model=SettingsResponse)
    async def read_settings(ident: str, request: Request):
        require_auth(request)
        summary = thread(ident).summary()
        return {
            k: summary.get(k)
            for k in ("model", "modelProvider", "reasoningEffort", "serviceTier", "actualModel")
        }

    @app.patch("/api/v1/threads/{ident}/settings", response_model=OperationResponse)
    async def settings(ident: str, body: SettingsBody, request: Request):
        identity = require_auth(request, "model")
        thread(ident)
        fields = body.model_dump(exclude_unset=True, exclude={"operationId", "connectionEpoch"})

        def claim():
            current = request_identity(request)
            if (
                manager.epoch != body.connectionEpoch
                or current is None
                or current.device_id != identity.device_id
                or not current.permits("model")
                or password_change_required(current)
            ):
                raise Conflict("会话连接或身份已变化，请刷新。")

        async def change(op):
            guard = {"before_send": claim} if body.connectionEpoch is not None else {}
            if guard:
                claim()
            if "permissions" in fields:
                await usage.change_profile(ident, body.permissions, **guard)
            else:
                await usage.change(ident, fields, **guard)

        if "permissions" in fields:
            if len(fields) != 1 or not body.permissions:
                raise HTTPException(422, "请单独选择有效的权限模式。")
            return await execute(request, body, "permissions:" + ident, "model", change)
        if "model" in fields and fields["model"] is None or "effort" in fields and fields["effort"] is None:
            raise HTTPException(422, "模型与推理强度不能设为空。")
        return await execute(request, body, "settings:" + ident, "model", change)

    @app.get("/api/v1/account", response_model=AccountResponse)
    async def account(request: Request):
        require_auth(request)
        return await usage.account()

    @app.get("/api/v1/account/limits", response_model=LimitsResponse)
    async def limits(request: Request, refresh: bool = False):
        require_auth(request)
        return await usage.limits(refresh)

    @app.get("/api/v1/account/usage", response_model=UsageResponse)
    async def usage_activity(request: Request):
        require_auth(request)
        return await usage.activity()

    @app.get("/api/v1/threads/{ident}", response_model=ThreadDetail)
    @app.get("/api/threads/{ident}", response_model=ThreadDetail)
    async def detail(
        ident: str,
        request: Request,
        itemLimit: int | None = Query(default=None, ge=1, le=TRANSCRIPT_MAX_PAGE_SIZE),
        view: Literal["all", "messages"] = "all",
    ):
        identity = require_auth(request)
        try:
            live = manager.require(ident)
        except KeyError:
            async with read_slot(identity, ident):
                scope = await manager.read_scope(ident)
                return scope.state.detail(itemLimit, view == "messages")
        if manager.approval_recovery_candidates(live):
            async with read_slot(identity, ident):
                await manager.recover_approval_contexts(live)
        return live.detail(itemLimit, view == "messages")

    @app.post("/api/v1/threads/{ident}/fork", response_model=OperationResponse)
    async def fork_thread(ident: str, body: ForkBody, request: Request):
        require_auth(request, "manage")
        thread(ident)
        advanced.gate()
        return await execute(
            request, body, f"thread.fork:{ident}", "manage", lambda op: advanced.fork(ident, body.turnId)
        )

    @app.post("/api/v1/threads/{ident}/compact", response_model=OperationResponse)
    async def compact_thread(ident: str, body: OperationBody, request: Request):
        require_auth(request, "manage")
        thread(ident)
        advanced.gate()
        return await execute(
            request,
            body,
            f"thread.compact:{ident}",
            "manage",
            lambda op: advanced.compact(ident),
            pending=True,
        )

    @app.post("/api/v1/threads/{ident}/history-search", response_model=HistorySearchPage)
    async def search_history(ident: str, body: SearchBody, request: Request):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await history_search.page(ident, body.query, body.cursor)

    @app.get("/api/v1/threads/{ident}/transcript", response_model=TranscriptPage)
    async def transcript(
        ident: str,
        request: Request,
        cursor: str | None = Query(default=None, max_length=8192),
        limit: int = Query(default=TRANSCRIPT_PAGE_SIZE, ge=1, le=TRANSCRIPT_MAX_PAGE_SIZE),
        view: Literal["all", "messages"] = "all",
        archived: bool = False,
    ):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.transcript(ident, cursor, limit, view, archived=archived)

    @app.get("/api/v1/threads/{ident}/turns/{turn_id}/activity", response_model=ActivityPage)
    async def turn_activity(
        ident: str,
        turn_id: str,
        request: Request,
        cursor: str | None = Query(default=None, max_length=8192),
        limit: int = Query(default=TRANSCRIPT_PAGE_SIZE, ge=1, le=TRANSCRIPT_MAX_PAGE_SIZE),
        archived: bool = False,
    ):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.turn_activity(ident, turn_id, cursor, limit, archived=archived)

    @app.get("/api/v1/threads/{ident}/interactions", response_model=InteractionsResponse)
    @app.get("/api/threads/{ident}/requests")
    async def requests(ident: str, request: Request):
        identity = require_auth(request)
        state = thread(ident)
        if manager.approval_recovery_candidates(state):
            async with read_slot(identity, ident):
                await manager.recover_approval_contexts(state)
        return {"pending": state.public_pending(), "needsAttention": state.summary()["needsAttention"]}

    @app.get("/api/v1/threads/{ident}/turns", response_model=TranscriptPage)
    @app.get("/api/threads/{ident}/history")
    async def history(
        ident: str, request: Request, cursor: str | None = Query(default=None, max_length=8192)
    ):
        identity = require_auth(request)
        async with read_slot(identity, ident):
            return await manager.history(ident, cursor)

    @app.post("/api/v1/threads/{ident}/messages", response_model=OperationResponse)
    @app.post("/api/threads/{ident}/message", response_model=OperationResponse)
    async def message(ident: str, body: Message, request: Request):
        identity = require_auth(request, "message")
        thread(ident)
        if not body.text.strip():
            raise HTTPException(400, "请输入消息。")

        def claim():
            if (
                manager.epoch != body.connectionEpoch
                or require_auth(request, "message").device_id != identity.device_id
            ):
                raise Conflict("会话连接或身份已变化，请刷新。")

        async def send(op):
            guard = {"before_send": claim} if body.connectionEpoch is not None else {}
            if guard:
                claim()
            if not body.images:
                return await manager.send_message(ident, body.text, body.expectedTurnId, op, **guard)
            catalog = await usage.models(ident)
            model = thread(ident).summary()["model"]
            available = next((item for item in catalog["items"] if item["model"] == model), None)
            if not available or "image" not in (available.get("inputModalities") or []):
                raise Conflict("当前模型图片输入能力不可用。")
            try:
                images = await asyncio.to_thread(image_inputs, body.images)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            return await manager.send_message(ident, body.text, body.expectedTurnId, op, images, **guard)

        return await execute(request, body, f"message:{ident}", "message", send)

    @app.post("/api/v1/threads/{ident}/interrupt", response_model=OperationResponse)
    @app.post("/api/threads/{ident}/interrupt", response_model=OperationResponse)
    async def interrupt(ident: str, body: Interrupt, request: Request):
        identity = require_auth(request, "message")
        thread(ident)

        def claim():
            if (
                manager.epoch != body.connectionEpoch
                or require_auth(request, "message").device_id != identity.device_id
            ):
                raise Conflict("会话连接或身份已变化，请刷新。")

        async def stop(_op):
            guard = {"before_send": claim} if body.connectionEpoch is not None else {}
            if guard:
                claim()
            await manager.interrupt(ident, body.expectedTurnId, **guard)

        return await execute(
            request,
            body,
            f"interrupt:{ident}",
            "message",
            stop,
        )

    @app.post("/api/v1/threads/{ident}/interactions/{key}/responses", response_model=OperationResponse)
    @app.post("/api/threads/{ident}/requests/{key}/answer", response_model=OperationResponse)
    async def answer(ident: str, key: str, body: Answer, request: Request):
        identity = require_auth(request, "approve")
        epoch = body.connectionEpoch or manager.epoch
        target = thread(ident)
        asynchronous = key in target.async_pending
        if asynchronous:
            require_auth(request, "message")

        def claim():
            current = request_identity(request)
            if (
                manager.epoch != epoch
                or current is None
                or current.device_id != identity.device_id
                or not current.permits("approve")
                or ((asynchronous or key in target.async_pending) and not current.permits("message"))
                or password_change_required(current)
            ):
                raise Conflict("会话连接或身份已变化，请重新核对请求。")

        async def respond(op):
            claim()
            await manager.answer(ident, key, body.choice, body.answers, op, before_send=claim)

        return await execute(request, body, f"answer:{ident}:{key}", "approve", respond, pending=True)

    @app.websocket("/api/v1/events")
    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        if config.auth_mode == "ssh" and (ssh_listener is None or not ssh_listener.matches(ws.scope)):
            await ws.close(code=1008)
            return
        if ws.headers.get("origin") not in config.origins:
            await ws.close(code=1008)
            return
        identity = request_identity(ws)
        if identity is None or password_change_required(identity):
            await ws.close(code=1008)
            return
        try:
            auth.limit(identity)
        except HTTPException:
            await ws.close(code=1013)
            return
        device = identity.device_id
        if sum(device_watchers.values()) >= 32 or device_watchers.get(device, 0) >= 4:
            await ws.close(code=1013)
            return
        device_watchers[device] = device_watchers.get(device, 0) + 1

        def release_device():
            if device_watchers[device] == 1:
                device_watchers.pop(device)
            else:
                device_watchers[device] -= 1

        try:
            await ws.accept()
        except BaseException:
            release_device()
            raise
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        manager.watchers.add(queue)
        queue.put_nowait(manager.revision)
        receive = asyncio.create_task(ws.receive())
        previous = None
        stream = event_health.opened()
        try:
            while True:
                changed = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {receive, changed}, timeout=5, return_when=asyncio.FIRST_COMPLETED
                )
                if receive in done:
                    changed.cancel()
                    await asyncio.gather(changed, return_exceptions=True)
                    break  # event stream is server-to-client only
                if changed not in done:
                    changed.cancel()
                    await asyncio.gather(changed, return_exceptions=True)
                if request_identity(ws) != identity or password_change_required(identity):
                    break
                current = manager.state()
                payload = (
                    state_event(previous, current)
                    if ws.url.path == "/api/v1/events"
                    else {"type": "changed", "revision": manager.revision, "epoch": manager.epoch}
                )
                await asyncio.wait_for(ws.send_json(payload), timeout=5)
                previous = current
                event_health.progress(stream)
        except (OSError, TimeoutError):
            event_health.send_failures += 1
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            event_health.closed(stream)
            release_device()
            receive.cancel()
            await asyncio.gather(receive, return_exceptions=True)
            manager.watchers.discard(queue)
            try:
                await ws.close()
            except (WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
                pass

    if (config.frontend / "assets").is_dir():
        app.mount("/assets", PublicAssets(directory=config.frontend / "assets"), name="assets")

    @app.get("/manifest.webmanifest")
    async def manifest(request: Request):
        path = config.frontend / "manifest.webmanifest"
        if not path.is_file():
            return JSONResponse({}, status_code=404)
        if not combined:
            return FileResponse(path, media_type="application/manifest+json")
        data = json.loads(path.read_text(encoding="utf-8"))
        if request.url.path == "/central/manifest.webmanifest":
            data.update(id="/central/", scope="/central/", start_url="/central/", name="Codex RC Central")
        else:
            data.update(start_url="/?mode=local", name="Codex RC Local")
        return JSONResponse(data, media_type="application/manifest+json")

    @app.get("/sw.js")
    async def service_worker():
        return (
            FileResponse(config.frontend / "sw.js", media_type="application/javascript")
            if (config.frontend / "sw.js").is_file()
            else JSONResponse({}, status_code=404)
        )

    @app.get("/icons/{name}")
    async def icons(name: str):
        if (
            name not in {"icon.svg", "icon-192.png", "icon-512.png"}
            or not (config.frontend / "icons" / name).is_file()
        ):
            raise HTTPException(404)
        return FileResponse(config.frontend / "icons" / name)

    @app.get("/")
    async def index():
        if not (config.frontend / "index.html").is_file():
            return JSONResponse(
                {"detail": "Build the frontend first: npm --prefix frontend run build"}, status_code=503
            )
        return FileResponse(config.frontend / "index.html")

    if combined:
        app.add_api_route("/central/", index, include_in_schema=False)
        app.add_api_route("/central/sw.js", service_worker, include_in_schema=False)
        app.add_api_route("/central/manifest.webmanifest", manifest, include_in_schema=False)

    declare_contract(app, "v1")
    return app
