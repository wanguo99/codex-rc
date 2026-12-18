"""Central Web authentication, environment management and scoped Codex APIs."""

from __future__ import annotations

import asyncio

import re

import sqlite3
import sys
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from uuid import uuid4
from time import time

from ..http_contract import declare_contract, SessionRequired
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import __version__
from ..domain import Conflict
from ..monitor import observe_runtime
from ..schemas import ErrorResponse, AuthResponse, AcceptedResponse, PasswordChangeBody
from ..prompt_library import PromptLibraryView, read_prompts, write_prompts
from ..passwords import trusted_bootstrap_listener
from ..platform import host
from ..static_assets import PublicAssets
from .budget import ReadBudget, ReadFailureLog, ReadLimitExceeded
from .auth import CentralAuth, RecentAuthRequired
from .web_identity import recently_confirmed
from .accounts import install_account_routes
from .support_tickets import install_support_routes
from .offboarding import depart, set_platform_role
from .config import CentralConfig
from .environments import install_environment_routes
from .registry import TargetRegistry
from .runtime import TargetConnections
from .connections import install_connection_routes
from .catalog import TargetReadUnavailable, install_catalog_routes
from .events import install_catalog_events
from .controls import install_control_routes
from .preferences import install_preference_routes
from .notifications import CentralPush, install_push_routes
from .project_files import PROJECT_FILE_PATTERN, install_project_file_routes
from .repository import SCHEMA_VERSION, CentralRepository, CentralIdentity
from .trusted_hosts import DirectSSHHosts, RemoteOnlySSHHosts, load_user_known_hosts, load_system_loopback_key
from .schemas import (
    LoginBody,
    ConfirmIdentityBody,
    CreateUserBody,
    SetUserBody,
    SetPlatformRoleBody,
    SessionView,
    UserView,
    UserList,
    WorkspaceList,
    MemberList,
    DevicesView,
    TargetList,
    TargetView,
    DeploymentView,
    HealthView,
    CentralDiagnostics,
)

from .tab_sessions import COOKIE as COOKIE
from .tab_sessions import TabSessionRouting, cookie_name, cookie_path, session_token, tab_slot


def create_central_app(
    config: CentralConfig,
    *,
    require_bootstrap=False,
    operational_metrics=False,
):
    from ..audit import configure as configure_audit

    from ..recovery import require_released

    require_released(config.database)
    repo = CentralRepository(config.database, serving=True)
    with repo.db(write=True) as db:
        repo.upgrade(db, SCHEMA_VERSION)
        configure_audit(db, "created_at", config.audit_policy)
    if require_bootstrap and not repo.has_admin():
        raise ValueError("Initialize the central administrator using codex-rc init-central first.")
    auth = CentralAuth(repo, config.session_key, remember_days=config.remember_days)

    direct_hosts = None
    local_addresses = (config.host, config.lan_host) if config.lan_host else (config.host,)
    if config.ssh_direct_only:
        from .first_use_ssh import FirstUseSSH

        user_hosts = (
            load_user_known_hosts(config.ssh_user_known_hosts) if config.ssh_user_known_hosts else None
        )
        first_use = (
            FirstUseSSH(config.database.parent / "ssh-first-use-known-hosts", config.ssh_first_use_networks)
            if config.ssh_first_use_networks
            else None
        )
        direct_hosts = DirectSSHHosts(
            config.ssh_hosts, user_hosts, local_addresses=local_addresses, first_use=first_use
        )
    local_guard = direct_hosts
    if config.windows_ssh_hosts and local_guard is None:
        loopback = load_system_loopback_key()
        local_guard = DirectSSHHosts(
            {("127.0.0.1", 22): loopback} if loopback else {}, local_addresses=local_addresses
        )
    remote_guard = None
    if sys.platform == "win32":
        remote_guard = RemoteOnlySSHHosts(
            config.ssh_hosts,
            config.windows_ssh_hosts,
            local_addresses=host.local_addresses,
            local_public_key=host.local_ssh_public_key,
        )
    registry = TargetRegistry(
        repo,
        direct_hosts=direct_hosts,
        windows_hosts=config.windows_ssh_hosts,
        local_guard=local_guard,
        self_ssh=config.self_ssh,
        remote_guard=remote_guard,
    )
    connections = TargetConnections(registry)
    push = CentralPush(connections, config.session_key, config.push_contact)

    @asynccontextmanager
    async def lifespan(app):
        recovery = app.state.operation_journal.recovery
        recovery_task = asyncio.create_task(recovery.maintain())
        push_task = asyncio.create_task(push.run()) if push.vapid else None
        metrics_task = (
            asyncio.create_task(observe_runtime(config.database, "central", app.state.operational_counts))
            if operational_metrics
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
            await connections.close()
            recovery_task.cancel()
            await asyncio.gather(recovery_task, return_exceptions=True)
            try:
                await recovery.reconcile()
            finally:
                await recovery.writer.close()

    app = FastAPI(
        lifespan=lifespan,
        title="Codex RC Central",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        responses={
            status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 405, 409, 413, 422, 429, 503)
        },
    )
    # Canonical API paths are exact; never redirect a tab-scoped call to the default cookie path.
    app.router.redirect_slashes = False
    app.state.repository = repo
    app.state.auth = auth
    app.state.connections = connections
    app.state.push = push
    app.state.read_budget = ReadBudget()
    app.state.snapshot_budget = ReadBudget()
    read_failures = ReadFailureLog()
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=sorted({urlsplit(x).hostname for x in config.origins}),
        www_redirect=False,
    )

    def error(status, detail, code=None, headers=None, *, request=None, refused=False, limit=None):
        data = {"detail": detail, "code": code or f"HTTP_{status}", "requestId": str(uuid4())}
        if request is not None:
            read_failures.record(request, status, data["requestId"], limit)
        if request is not None and getattr(request.scope.get("endpoint"), "operation_write", False):
            # Verification can also fail after a successful native write. Do
            # not reveal which records exist to a caller without current scope.
            data.update(
                phase="before_dispatch" if refused else "unverified",
                nextAction="correct" if refused else "reconcile",
            )
        return JSONResponse(data, status_code=status, headers=headers)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "POST", "PATCH", "DELETE"} and not (
            request.method == "PUT" and request.url.path == "/api/v2/prompts"
        ):
            response = error(405, "Method not allowed")
        elif tab_slot(request) and request.url.path.startswith("/api/v2/push"):
            response = error(403, "独立标签页不使用浏览器共享的后台通知订阅。")
        elif request.method not in {"GET", "HEAD"} and request.headers.get("origin") not in config.origins:
            response = error(403, "Access from an untrusted origin is not allowed.")
        elif request.method not in {"GET", "HEAD"}:
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                length = -1
            message_upload = request.method == "POST" and re.fullmatch(
                r"/api/v2/targets/[^/]+/threads/[^/]+/messages", request.url.path
            )
            project_upload = request.method == "POST" and PROJECT_FILE_PATTERN.fullmatch(request.url.path)
            max_body = (
                config.message_limits.project_file_bytes
                if project_upload
                else (18 * 1024 * 1024 if message_upload else 128 * 1024)
            )
            if length < 0 or length > max_body or request.headers.get("transfer-encoding"):
                response = error(413, "Request body is too large")
            elif project_upload or (message_upload and length > 128 * 1024):
                # Reject unauthenticated large bodies before JSON/image parsing.
                identity = auth.identity(session_token(request))
                if not identity or (request.headers.get("x-rc-device") not in (None, identity.device_id)):
                    response = error(401, "请先登录。")
                elif auth.requires_password_change(identity):
                    response = error(403, "请先修改初始密码。")
                else:
                    response = await call_next(request)
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        if request.method in {"GET", "HEAD"} and request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "no-store")
        else:
            response.headers["Cache-Control"] = "no-store"
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' "
                + " ".join(x.replace("https://", "wss://", 1) for x in config.origins)
                + "; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        if config.hsts_seconds:
            response.headers["Strict-Transport-Security"] = f"max-age={config.hsts_seconds}"
        return response

    app.add_middleware(TabSessionRouting)

    @app.exception_handler(TargetReadUnavailable)
    async def target_read_error(request, exc):
        return error(503, exc.detail, "TARGET_READ_UNAVAILABLE", request=request)

    @app.exception_handler(RecentAuthRequired)
    async def recent_identity(request, exc):
        return error(403, exc.detail, "RECENT_AUTH_REQUIRED")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return error(
            exc.status_code,
            exc.detail if isinstance(exc.detail, str) else "请求失败。",
            code=getattr(exc, "code", None),
            headers=exc.headers,
            request=request,
            refused=getattr(exc, "refused", False),
            limit=exc.limit if isinstance(exc, ReadLimitExceeded) else None,
        )

    @app.exception_handler(Conflict)
    async def state_conflict(request, exc):
        return error(409, str(exc), getattr(exc, "code", None), request=request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        if any(e["loc"] == ("body", "contextVersion") for e in exc.errors()):
            return error(
                422,
                "缺少有效的交互版本，请刷新后重新选择。",
                "INTERACTION_VERSION_REQUIRED",
                request=request,
                refused=True,
            )
        if any(e["loc"] == ("body", "batchId") and e["type"] == "missing" for e in exc.errors()):
            return error(
                422, "缺少批次 ID，请刷新页面后重新核对。", "BATCH_ID_REQUIRED", request=request, refused=True
            )
        return error(422, "请求格式不正确。", "INVALID_REQUEST", request=request, refused=True)

    @app.exception_handler(sqlite3.Error)
    async def database_error(request, exc):
        return error(503, "中心数据服务暂不可用。", request=request)

    @app.exception_handler(KeyError)
    async def missing_object(request, exc):
        return error(404, "运行环境或登记记录不可用。", request=request)

    @app.exception_handler(PermissionError)
    async def changed_identity(request, exc):
        return error(403, "授权已变化，请重新登录。", request=request)

    def require(
        request: Request, *, admin=False, recent=False, allow_password_change=False
    ) -> CentralIdentity:
        identity = auth.identity(session_token(request))
        if not identity:
            raise SessionRequired()
        expected_device = request.headers.get("x-rc-device")
        if expected_device is not None and expected_device != identity.device_id:
            raise SessionRequired("登录身份已变化，请刷新。")
        auth.limit(identity)
        if not allow_password_change and auth.requires_password_change(identity):
            raise HTTPException(403, "请先修改初始密码。")
        if admin and identity.platform_role != "admin":
            raise HTTPException(403, "当前用户无管理权限。")
        if recent:
            auth.require_recent(identity)
        return identity

    @app.get("/api/v2/deployment", response_model=DeploymentView)
    async def deployment():
        return {
            "mode": "central",
            "apiVersion": 2,
            "stage": "M8-candidate",
            "messageLimits": config.message_limits,
        }

    @app.get("/api/v2/health/live", response_model=HealthView)
    async def live():
        return {"status": "ok", "mode": "central"}

    @app.get("/api/v2/health/ready", response_model=HealthView, responses={503: {"model": HealthView}})
    async def ready():
        status = repo.has_admin()
        return JSONResponse(
            {"status": "ready" if status else "unavailable", "mode": "central"},
            status_code=200 if status else 503,
        )

    @app.get("/api/v2/diagnostics", response_model=CentralDiagnostics)
    async def diagnostics(request: Request):
        owner = require(request)
        journal = app.state.operation_journal
        budget = app.state.read_budget
        unresolved = journal.unresolved_targets(owner)
        scopes = {}

        async def identify(target):
            try:
                budget.acquire(owner.user_id, target)
                try:
                    async with asyncio.timeout(0.5):
                        scopes[target] = await app.state.operation_executor.scope(
                            owner, target, reconcile=False
                        )
                finally:
                    budget.release(owner.user_id, target)
            except (HTTPException, Conflict, KeyError, PermissionError, TimeoutError):
                # The target may be busy, unavailable or have changed. Never
                # reconnect or infer there are zero outstanding operations.
                return

        if unresolved:
            await asyncio.gather(
                *(
                    identify(t["id"])
                    for t in connections.target_views(owner)
                    if t["manageable"] and t["connectionState"] == "online" and t["id"] in unresolved
                )
            )
        targets = []
        with repo.db() as db:
            registry.require_active(db, owner)
            for target in connections.target_views(owner):
                ident = target["id"]
                if not target["manageable"]:
                    continue
                scan = connections.scan_diagnostics(owner, ident)
                scope = scopes.get(ident)
                if scope and (not scan or scope.epoch != scan["epoch"]):
                    scope = None
                try:
                    operations = journal.diagnostics(db, owner, ident, scope)
                except KeyError:
                    continue
                targets.append(
                    {
                        "targetId": ident,
                        "state": target["connectionState"],
                        "inFlightReads": budget.targets.get(ident, 0)
                        + app.state.snapshot_budget.targets.get(ident, 0),
                        "scan": scan,
                        "operations": operations,
                    }
                )
        return {
            "mode": "central",
            "targets": targets,
            "activeConnections": sum(t["state"] in {"online", "connecting"} for t in targets),
            "inFlightReads": budget.owners.get(owner.user_id, 0)
            + app.state.snapshot_budget.owners.get(owner.user_id, 0),
            "eventStreams": app.state.central_user_watchers.get(owner.user_id, 0),
        }

    @app.get("/api/v2/prompts", response_model=PromptLibraryView)
    async def get_prompts(request: Request):
        identity = require(request)
        with repo.db() as conn:
            registry.require_active(conn, identity)
            return read_prompts(conn, identity.workspace_id + ":" + identity.user_id)

    @app.put("/api/v2/prompts", response_model=PromptLibraryView)
    async def put_prompts(body: PromptLibraryView, request: Request):
        identity = require(request)
        with repo.db(write=True) as conn:
            registry.require_active(conn, identity)
            return write_prompts(conn, identity.workspace_id + ":" + identity.user_id, body)

    @app.get("/api/v2/auth/session", response_model=SessionView, response_model_exclude_unset=True)
    async def session(request: Request):
        identity = auth.identity(session_token(request))
        policy = {
            "accountTickets": True,
            "accountRecovery": True,
            "tabSessions": True,
            "supportTickets": True,
        }
        if config.public_registration:
            policy["publicRegistration"] = True
        if config.remember_days != 30:
            policy["rememberDays"] = config.remember_days
        if not identity:
            return {"authenticated": False, **policy}
        return {
            "authenticated": True,
            "mustChangePassword": auth.requires_password_change(identity),
            **policy,
            **(
                {"initialPasswordPolicy": config.initial_password_policy, "canOffboard": True}
                if identity.platform_role == "admin"
                else {}
            ),
            "needsConfirmation": not recently_confirmed(identity.issued_at, time()),
            "user": {
                "id": identity.user_id,
                "username": identity.username,
                "platformRole": identity.platform_role,
            },
            "workspace": repo.workspace(identity),
            "deviceId": identity.device_id,
        }

    def restore_saved_environments(token):
        # Connection tasks are scheduled only after successful, recent Web
        # authentication. First-login password changes must finish first.
        try:
            identity = auth.identity(token)
            if identity and not auth.requires_password_change(identity):
                connections.restore_after_login(identity, config.database.parent)
        except (PermissionError, KeyError, Conflict, sqlite3.Error):
            # Connection recovery is best-effort, not part of Web authentication.
            pass

    @app.post("/api/v2/auth/login", response_model=AuthResponse)
    async def login(body: LoginBody, request: Request):
        token = await auth.login(
            body.username,
            body.password.get_secret_value(),
            body.remember,
            request.client.host if request.client else "local",
            bootstrap_allowed=trusted_bootstrap_listener(request, config),
        )
        # A successful replacement login invalidates the previous browser device.
        old = auth.identity(session_token(request))
        if old:
            try:
                repo.revoke(old.user_id, old.device_id)
            except KeyError:
                pass
        restore_saved_environments(token)
        res = JSONResponse({"authenticated": True})
        res.set_cookie(
            cookie_name(request),
            token,
            max_age=auth.remember_seconds if body.remember and auth.remember_seconds else None,
            httponly=True,
            secure=True,
            samesite="strict",
            path=cookie_path(request),
        )
        return res

    @app.post("/api/v2/auth/password", response_model=AuthResponse)
    async def change_password(body: PasswordChangeBody, request: Request):
        identity = require(request, allow_password_change=True)
        token = await auth.change_password(
            identity,
            body.currentPassword.get_secret_value(),
            body.newPassword.get_secret_value(),
            body.remember,
            request.client.host if request.client else "local",
            bootstrap_allowed=trusted_bootstrap_listener(request, config),
        )
        restore_saved_environments(token)
        response = JSONResponse({"authenticated": True})
        response.set_cookie(
            cookie_name(request),
            token,
            max_age=auth.remember_seconds if body.remember and auth.remember_seconds else None,
            secure=True,
            httponly=True,
            samesite="strict",
            path=cookie_path(request),
        )
        return response

    @app.post("/api/v2/auth/confirm", response_model=AcceptedResponse)
    async def confirm_identity(body: ConfirmIdentityBody, request: Request):
        identity = require(request)
        await auth.confirm(
            identity, body.password.get_secret_value(), request.client.host if request.client else ""
        )
        return {"accepted": True}

    @app.post("/api/v2/auth/logout", response_model=AuthResponse)
    async def logout(
        request: Request,
        expected: str | None = Header(
            None,
            alias="X-RC-Device",
            description="Expected browser device ID for a scoped logout. A scoped response does not replace browser cookies.",
        ),
    ):
        identity = auth.identity(session_token(request))
        if identity:
            if expected is not None and expected != identity.device_id:
                raise SessionRequired("登录身份已变化，请刷新。")
            auth.logout(identity)
        res = JSONResponse({"authenticated": False})
        # A delayed scoped response must not replace another tab's newer cookie.
        if expected is not None:
            return res
        res.delete_cookie(
            cookie_name(request), secure=True, httponly=True, samesite="strict", path=cookie_path(request)
        )
        return res

    @app.get("/api/v2/devices", response_model=DevicesView)
    async def devices(request: Request):
        identity = require(request)
        return {"currentDeviceId": identity.device_id, "items": repo.devices(identity.user_id)}

    @app.delete("/api/v2/devices/{device_id}", response_model=AcceptedResponse)
    async def revoke_device(device_id: str, request: Request):
        identity = require(request, recent=True)
        try:
            repo.revoke(identity.user_id, device_id)
        except KeyError:
            raise HTTPException(404, "设备不可用。") from None
        repo.audit(identity, "device.revoke", "success", device_id)
        return {"accepted": True}

    install_account_routes(app, repo, auth, config, require, connections.stop_user)
    install_support_routes(app, repo, require)

    @app.get("/api/v2/admin/users", response_model=UserList)
    async def users(request: Request):
        require(request, admin=True)
        return {"items": repo.list_users()}

    @app.post("/api/v2/admin/users", response_model=UserView, status_code=201)
    async def create_user(body: CreateUserBody, request: Request):
        identity = require(request, admin=True, recent=True)
        if config.initial_password_policy == "random":
            raise HTTPException(422, "当前策略要求生成随机初始密码。")
        try:
            result = await auth.new_user(
                body.username, body.password.get_secret_value(), identity, role=body.platformRole
            )
        except PermissionError:
            raise HTTPException(403, "管理员授权已变化。") from None
        except sqlite3.IntegrityError:
            raise HTTPException(409, "用户名已存在。") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return result

    @app.patch("/api/v2/admin/users/{user_id}", response_model=UserView)
    async def set_user(user_id: str, body: SetUserBody, request: Request):
        identity = require(request, admin=True, recent=True)
        try:
            result = repo.set_enabled(user_id, body.enabled, identity)
        except KeyError:
            raise HTTPException(404, "用户不可用。") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        if not body.enabled:
            await connections.stop_user(user_id)
        return result

    @app.patch("/api/v2/admin/users/{user_id}/role", response_model=UserView)
    async def change_role(user_id: str, body: SetPlatformRoleBody, request: Request):
        actor = require(request, admin=True, recent=True)
        try:
            result, changed = set_platform_role(
                repo,
                user_id,
                body.platformRole,
                actor,
            )
        except KeyError:
            raise HTTPException(404, "用户不可用。") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        if changed:
            await connections.stop_user(user_id)
        return result

    @app.post("/api/v2/admin/users/{user_id}/offboard", response_model=UserView)
    async def offboard_user(user_id: str, request: Request):
        actor = require(request, admin=True, recent=True)
        try:
            result = depart(
                repo,
                user_id,
                actor,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        await connections.stop_user(user_id)
        return result

    @app.get("/api/v2/workspaces", response_model=WorkspaceList)
    async def workspaces(request: Request):
        identity = require(request)
        return {"items": [repo.workspace(identity)]}

    @app.get("/api/v2/workspaces/{workspace_id}/members", response_model=MemberList)
    async def members(workspace_id: str, request: Request):
        identity = require(request)
        if workspace_id != identity.workspace_id:
            raise HTTPException(404, "工作区不可用。")
        return {"items": [{"userId": identity.user_id, "username": identity.username, "role": "owner"}]}

    @app.get("/api/v2/targets", response_model=TargetList)
    async def targets(request: Request):
        return {"items": connections.target_views(require(request))}

    @app.get("/api/v2/targets/{target_id}", response_model=TargetView)
    async def target(target_id: str, request: Request):
        identity = require(request)
        try:
            return connections.target_views(identity, target_id)[0]
        except KeyError:
            raise HTTPException(404, "运行环境不可用。") from None

    install_environment_routes(
        app, registry, require, connections, direct_hosts or config.ssh_hosts, config.database.parent
    )
    install_connection_routes(app, connections, require, config.database.parent)
    install_catalog_routes(app, connections, require, config.session_key)
    install_catalog_events(app, connections, auth, config.origins, config.database.parent)
    install_control_routes(app, connections, require, config.session_key, config.message_limits)
    install_project_file_routes(app, connections, require)
    install_preference_routes(app, connections, require, config.session_key)
    install_push_routes(app, push, require)
    if (config.frontend / "assets").is_dir():
        app.mount("/assets", PublicAssets(directory=config.frontend / "assets"), name="assets")

    @app.get("/manifest.webmanifest")
    async def manifest():
        path = config.frontend / "manifest.webmanifest"
        return (
            FileResponse(path, media_type="application/manifest+json")
            if path.is_file()
            else JSONResponse({}, status_code=404)
        )

    @app.get("/central/sw.js", include_in_schema=False)
    @app.get("/sw.js")
    async def service_worker():
        path = config.frontend / "sw.js"
        return (
            FileResponse(path, media_type="application/javascript")
            if path.is_file()
            else JSONResponse({}, status_code=404)
        )

    @app.get("/icons/{name}")
    async def icon(name: str):
        path = config.frontend / "icons" / name
        if name not in {"icon.svg", "icon-192.png", "icon-512.png"} or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    @app.get("/central/", include_in_schema=False)
    @app.get("/")
    async def index():
        path = config.frontend / "index.html"
        if not path.is_file():
            raise HTTPException(503, "Build the frontend first.")
        return FileResponse(path)

    declare_contract(app, "v2")
    return app
