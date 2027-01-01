"""Web authentication, environment management and scoped Codex APIs."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from contextlib import AsyncExitStack, asynccontextmanager
from urllib.parse import urlsplit
from uuid import uuid4

from ..http_contract import declare_contract, SessionRequired
from fastapi import FastAPI, Response, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool

from .. import __version__
from ..domain import Conflict
from ..monitor import observe_runtime
from ..schemas import ErrorResponse, AuthResponse, AcceptedResponse, PasswordChangeBody
from .notifications import Notifications, install_notifications
from .appearance import AppearanceChange, AppearanceView, appearance_with_changes
from ..prompt_library import PromptLibraryView, read_prompts, write_prompts
from ..passwords import trusted_bootstrap_listener
from ..static_assets import PublicAssets
from .budget import ReadFailureLog, ReadLimitExceeded
from . import updates
from .accounts import install_account_routes
from .offboarding import depart, set_platform_role
from .config import ServerConfig
from .services import build_services
from .environments import install_environment_routes
from .connections import install_connection_routes
from .catalog import TargetReadUnavailable, install_catalog_routes
from .events import install_catalog_events
from .controls import install_control_routes
from .preferences import install_preference_routes
from .project_files import (
    DIRECTORY_HEADER,
    DIRECTORY_PATTERN,
    PROJECT_FILE_PATTERN,
    install_project_file_routes,
)
from .repository import WebIdentity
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
    TargetList,
    TargetView,
    DeploymentView,
    HealthView,
    DiagnosticsView,
)

from .browser_login import browser_key, browser_version, login_response, session_token


def create_app(
    config: ServerConfig,
    *,
    require_bootstrap=False,
    operational_metrics=False,
    notices=None,
):
    services = build_services(config, require_bootstrap=require_bootstrap)
    repo, auth, registry = services.repository, services.auth, services.registry
    connections = services.connections
    notifications = Notifications(connections, config)
    connections.on_notice = notifications.enqueue

    async def stop_task(task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    @asynccontextmanager
    async def lifespan(app):
        recovery = services.operation_journal.recovery
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(recovery.writer.close)
            cleanup.push_async_callback(recovery.reconcile)
            cleanup.push_async_callback(stop_task, asyncio.create_task(recovery.maintain()))
            cleanup.push_async_callback(connections.close)
            cleanup.push_async_callback(stop_task, asyncio.create_task(notifications.run()))
            connections.resume_recovery()
            if notices is not None:
                cleanup.push_async_callback(stop_task, asyncio.create_task(notices.maintain()))
            if operational_metrics:
                metrics = observe_runtime(config.database, events.operational_counts)
                cleanup.push_async_callback(stop_task, asyncio.create_task(metrics))
            # Start last: unwinding a failed startup must not launch a SQLite scan
            # in a worker thread that cancellation of the coroutine cannot stop.
            cleanup.push_async_callback(stop_task, asyncio.create_task(connections.thread_cleanup.maintain()))
            yield

    app = FastAPI(
        lifespan=lifespan,
        title="Codex RC",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        responses={
            status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 405, 409, 413, 422, 429, 503)
        },
    )
    # Never redirect a mutation to another path.
    app.router.redirect_slashes = False
    read_failures = ReadFailureLog()
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=sorted({urlsplit(x).hostname for x in config.origins}),
        www_redirect=False,
    )

    def error(
        status, detail, code=None, headers=None, *, request=None, refused=False, limit=None, reason=None
    ):
        data = {"detail": detail, "code": code or f"HTTP_{status}", "requestId": str(uuid4())}
        if request is not None:
            read_failures.record(request, status, data["requestId"], limit, reason)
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
            request.method == "PUT"
            and request.url.path in {"/api/v2/prompts", "/api/v2/appearance", "/api/v2/notifications"}
        ):
            response = error(405, "Method not allowed")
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
                if not identity or (request.headers.get("x-rc-device") != identity.device_id):
                    response = error(401, "请先登录。")
                elif auth.requires_password_change(identity):
                    response = error(403, "请先修改初始密码。")
                elif project_upload and (
                    len(request.headers.getlist(DIRECTORY_HEADER)) != 1
                    or not re.fullmatch(DIRECTORY_PATTERN, request.headers[DIRECTORY_HEADER])
                ):
                    response = error(
                        422,
                        "缺少有效的工程目录版本，请更新或刷新页面后重新选择文件。",
                        "PROJECT_DIRECTORY_VERSION_REQUIRED",
                    )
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

    app.state.cookie_port = config.port
    from .terminal import install_terminal

    install_terminal(app, config, auth, connections)

    @app.exception_handler(TargetReadUnavailable)
    async def target_read_error(request, exc):
        return error(503, exc.detail, "TARGET_READ_UNAVAILABLE", request=request, reason=exc.category)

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
        return error(503, "Codex RC 数据服务暂不可用。", request=request)

    @app.exception_handler(KeyError)
    async def missing_object(request, exc):
        return error(404, "运行环境或登记记录不可用。", request=request)

    @app.exception_handler(PermissionError)
    async def changed_identity(request, exc):
        return error(403, "授权已变化，请重新登录。", request=request)

    def require(request: Request, *, admin=False, allow_password_change=False) -> WebIdentity:
        identity = auth.identity(session_token(request))
        if not identity:
            raise SessionRequired()
        expected_device = request.headers.get("x-rc-device")
        if expected_device != identity.device_id:
            raise SessionRequired("登录身份已变化，请刷新。")
        auth.limit(identity)
        if not allow_password_change and auth.requires_password_change(identity):
            raise HTTPException(403, "请先修改初始密码。")
        if admin and identity.platform_role != "admin":
            raise HTTPException(403, "当前用户无管理权限。")
        return identity

    @app.get("/api/v2/deployment", response_model=DeploymentView)
    async def deployment():
        return {
            "apiVersion": 2,
            "messageLimits": config.message_limits,
            "sshTerminal": config.ssh_terminal_enabled,
        }

    @app.get("/api/v2/health/live", response_model=HealthView)
    async def live():
        return {"status": "ok"}

    @app.get("/api/v2/health/ready", response_model=HealthView, responses={503: {"model": HealthView}})
    async def ready():
        status = repo.has_admin()
        return JSONResponse(
            {"status": "ready" if status else "unavailable"},
            status_code=200 if status else 503,
        )

    @app.get("/api/v2/diagnostics", response_model=DiagnosticsView)
    async def diagnostics(request: Request):
        """Withhold account-specific counts if a newer identity check is inconclusive or the
        account or connection changes before delivery. Unknown is not zero."""
        owner = require(request)
        journal = services.operation_journal
        budget = services.read_budget
        unresolved = journal.unresolved_targets(owner)
        scopes = {}

        async def identify(target):
            try:
                budget.acquire(owner.user_id, target)
                try:
                    async with asyncio.timeout(0.5):
                        scopes[target] = await services.operation_executor.scope(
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
                if scope and (
                    not scan
                    or scope.epoch != scan["epoch"]
                    or not services.operation_executor.diagnostics_current(owner, ident, scope)
                ):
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
                        + services.snapshot_budget.targets.get(ident, 0),
                        "scan": scan,
                        "operations": operations,
                    }
                )
        return {
            "targets": targets,
            "activeConnections": sum(t["state"] in {"online", "connecting"} for t in targets),
            "inFlightReads": budget.owners.get(owner.user_id, 0)
            + services.snapshot_budget.owners.get(owner.user_id, 0),
            "eventStreams": events.user_watchers.get(owner.user_id, 0),
        }

    appearance_slots = asyncio.Semaphore(4)

    async def appearance(identity, change=None):
        if appearance_slots.locked():
            raise HTTPException(429, "个人设置请求过多，请稍后重试。")
        async with appearance_slots:
            owners = connections.thread_cleanup.mute_owners(identity, change.settings) if change else None
            view, changed_mutes, layout_changed = await run_in_threadpool(
                appearance_with_changes,
                config.database,
                identity,
                change,
                registry=registry,
                mute_owners=owners,
            )
        if changed_mutes or layout_changed:
            appearance_changed(identity, changed_mutes, view.revision)
        return view

    def appearance_changed(identity, changed_mutes, revision):
        if changed_mutes:
            notifications.mutes_changed(identity, changed_mutes)
        events.appearance_changed(identity, revision)

    @app.get("/api/v2/appearance", response_model=AppearanceView)
    async def get_appearance(request: Request):
        return await appearance(require(request))

    @app.put("/api/v2/appearance", response_model=AppearanceView)
    async def put_appearance(body: AppearanceChange, request: Request):
        return await appearance(require(request), body)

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
    async def session(request: Request, response: Response):
        if request.query_params.get("capabilities"):
            return {"authenticated": False, "sharedLogin": True}
        key = browser_key(request, response)
        identity = auth.identity(session_token(request))
        policy = {
            "accountTickets": True,
            "accountRecovery": True,
            "sharedLogin": True,
        }
        if config.public_registration:
            policy["publicRegistration"] = True
        if config.remember_days != 30:
            policy["rememberDays"] = config.remember_days
        if not identity:
            with repo.db() as db:
                return {"authenticated": False, "loginVersion": browser_version(db, key), **policy}
        expected = request.headers.get("x-rc-device")
        if expected and expected != identity.device_id:
            raise SessionRequired("登录身份已变化，请刷新。")
        return {
            "authenticated": True,
            "mustChangePassword": auth.requires_password_change(identity),
            **policy,
            **(
                {"initialPasswordPolicy": config.initial_password_policy, "canOffboard": True}
                if identity.platform_role == "admin"
                else {}
            ),
            **(
                {"manageUpdates": True}
                if updates.enabled(config.database.parent / "updates", identity, notices)
                else {}
            ),
            "needsConfirmation": False,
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
    async def login(body: LoginBody, request: Request, version: str = Header(..., alias="X-RC-Login")):
        if auth.identity(session_token(request)):
            raise HTTPException(409, "此浏览器已有登录，请先退出。")
        token = await auth.login(
            body.username,
            body.password.get_secret_value(),
            body.remember,
            request.client.host if request.client else "local",
            browser=(browser_key(request), version),
            bootstrap_allowed=trusted_bootstrap_listener(request, config),
        )
        restore_saved_environments(token)
        return login_response(
            request, token, auth.remember_seconds if body.remember and auth.remember_seconds else None
        )

    @app.post("/api/v2/auth/password", response_model=AuthResponse)
    async def change_password(body: PasswordChangeBody, request: Request):
        identity = require(request, allow_password_change=True)
        key = browser_key(request)
        with repo.db() as db:
            version = browser_version(db, key)
        token = await auth.change_password(
            identity,
            body.currentPassword.get_secret_value(),
            body.newPassword.get_secret_value(),
            body.remember,
            request.client.host if request.client else "local",
            browser=(key, version),
            bootstrap_allowed=trusted_bootstrap_listener(request, config),
        )
        restore_saved_environments(token)
        return login_response(
            request, token, auth.remember_seconds if body.remember and auth.remember_seconds else None
        )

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
        expected: str = Header(..., alias="X-RC-Device"),
    ):
        identity = auth.identity(session_token(request))
        if identity:
            if expected != identity.device_id:
                raise SessionRequired("登录身份已变化，请刷新。")
            auth.logout(identity)
        # A delayed response must not overwrite a newer login.
        return {"authenticated": False}

    install_account_routes(app, repo, auth, config, require, connections.stop_user)
    updates.install_update_routes(app, repo, require, config.database.parent / "updates", notices)

    @app.get("/api/v2/admin/users", response_model=UserList)
    async def users(request: Request):
        require(request, admin=True)
        return {"items": repo.list_users()}

    @app.post("/api/v2/admin/users", response_model=UserView, status_code=201)
    async def create_user(body: CreateUserBody, request: Request):
        identity = require(request, admin=True)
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
        identity = require(request, admin=True)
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
        actor = require(request, admin=True)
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
        actor = require(request, admin=True)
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
        app, registry, require, connections, registry.direct_hosts or config.ssh_hosts, config.database.parent
    )
    install_connection_routes(app, connections, require, config.database.parent)
    install_catalog_routes(
        app,
        connections,
        require,
        config.session_key,
        services.read_budget,
        services.snapshot_budget,
        services.preferences.catalog_pins,
        services.operation_executor,
        terminal_enabled=config.ssh_terminal_enabled,
    )
    events = install_catalog_events(
        app,
        connections,
        auth,
        config.origins,
        config.database.parent,
        services.read_budget,
        services.snapshot_budget,
        notifications,
    )
    install_control_routes(
        app,
        connections,
        require,
        config.session_key,
        config.message_limits,
        services.operation_executor,
        services.read_budget,
    )
    # Compatibility for existing probes, fixtures and the process update notifier.
    app.state.notifications = notifications
    install_notifications(app, notifications, require)
    app.state.services = services
    for name in (
        "repository",
        "auth",
        "connections",
        "read_budget",
        "snapshot_budget",
        "operation_journal",
        "operation_executor",
    ):
        setattr(app.state, name, getattr(services, name))
    app.state.user_watchers = events.user_watchers
    app.state.announce_update = events.announce_update
    app.state.operational_counts = events.operational_counts
    install_project_file_routes(app, connections, require, config.session_key)
    install_preference_routes(app, services.preferences, require)
    connections.thread_cleanup.mutes_changed = appearance_changed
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

    @app.get("/login", include_in_schema=False)
    @app.get("/central/login", include_in_schema=False)
    @app.get("/central/", include_in_schema=False)
    @app.get("/")
    async def index():
        path = config.frontend / "index.html"
        if not path.is_file():
            raise HTTPException(503, "Build the frontend first.")
        return FileResponse(path)

    declare_contract(app, "v2")
    return app
