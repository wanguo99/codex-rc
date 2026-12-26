"""Authenticated environment registration. Proposals never initiate SSH discovery."""

import logging

from fastapi import HTTPException, Request

from ..schemas import AcceptedResponse
from ..domain import Conflict
from ..transport import TransportFailure
from ..rpc import RpcError
from .runtime import ConnectionLimit
from .registry import TargetRegistry
from .ownership import has_policy
from .schemas import (
    ApprovalList,
    ClaimBody,
    EnrollmentResult,
    EnvironmentBody,
    EnvironmentRequestList,
    TargetView,
    EnrollmentPolicy,
    SSHHostCheck,
    SSHHostConfirmation,
    SelfEnrollment,
    WindowsEnrollment,
    MacosEnrollment,
    ConnectionStatus,
    PasswordConnect,
)
from .ssh_connector import ApprovedSSHBinding, LINUX_DEFAULT_SOCKET_SUFFIX, SSHEndpoint
from .vault import CredentialVault, VaultUnavailable, read_vault_key, vault_available

log = logging.getLogger(__name__)


def install_environment_routes(app, registry: TargetRegistry, require, connections, trusted_hosts, directory):
    direct_hosts = registry.direct_hosts
    first_use = direct_hosts.first_use if direct_hosts is not None else None

    @app.get("/api/v2/enrollment-policy", response_model=EnrollmentPolicy)
    async def policy(request: Request):
        require(request)
        with registry.repo.db() as db:
            inventory = has_policy(db)
        return {
            "selfService": bool(trusted_hosts),
            "canRememberPassword": vault_available(directory, registry.repo),
            "directOnly": registry.direct_hosts is not None or registry.remote_guard is not None,
            "windowsAvailable": bool(registry.windows_hosts or (first_use and first_use.auto_networks))
            and not inventory,
            "firstUseAvailable": first_use is not None and not inventory,
        }

    def require_first_use(identity):
        with registry.repo.db() as db:
            registry.require_active(db, identity)
            if first_use is None or has_policy(db):
                raise HTTPException(403, "当前部署使用预先核验的 SSH 主机。")

    @app.post("/api/v2/ssh-host-check", response_model=SSHHostConfirmation)
    async def check_host(body: SSHHostCheck, request: Request):
        identity = require(request)
        endpoint = body.address, body.port
        try:
            SSHEndpoint(*endpoint, body.linuxUser, default_socket(body.linuxUser))
        except ValueError:
            raise HTTPException(422, "请检查 SSH 用户和目标地址。") from None
        if registry.windows_key(endpoint):
            with registry.repo.db() as db:
                if has_policy(db):
                    raise HTTPException(403, "当前部署未启用 Windows 接入。")
            return {"sshPlatform": "windows"}
        if trusted_hosts.get(endpoint):
            return {"sshPlatform": "linux"}
        require_first_use(identity)
        if direct_hosts.configured_pin(endpoint)[0]:
            raise HTTPException(403, "该地址已有独立的 SSH 主机信任配置，请核对配置。")
        result = await first_use.discover(identity, endpoint, body.linuxUser, direct_hosts.loopback_keys)
        require_first_use(identity)
        return result

    def default_socket(user):
        return f"/home/{user}{LINUX_DEFAULT_SOCKET_SUFFIX}"

    @app.post("/api/v2/enroll-ssh", response_model=ConnectionStatus, status_code=201)
    async def enroll(body: SelfEnrollment, request: Request):
        identity = require(request)
        endpoint = body.address, body.port
        key = trusted_hosts.get(endpoint)
        if body.confirmationId is not None:
            require_first_use(identity)
            if registry.windows_key(endpoint) or (not key and direct_hosts.configured_pin(endpoint)[0]):
                raise HTTPException(403, "该地址已有独立的 SSH 主机信任配置，请核对配置。")
            key = first_use.confirm(identity, endpoint, body.linuxUser, body.confirmationId, key)
        if not key:
            raise HTTPException(403, "此 SSH 主机不在部署的可信主机范围内。") from None
        try:
            binding = ApprovedSSHBinding(
                body.address,
                body.port,
                body.linuxUser,
                default_socket(body.linuxUser),
                key,
            )
        except ValueError:
            raise HTTPException(422, "请检查 SSH 用户和目标地址。") from None
        return await verify_enrollment(identity, body, binding)

    @app.post("/api/v2/enroll-macos-ssh", response_model=ConnectionStatus, status_code=201)
    async def enroll_macos(body: MacosEnrollment, request: Request):
        """Requires macosAvailable. Only the isolated Rust server advertises this capability."""
        require(request)
        raise HTTPException(403, "当前部署未启用 macOS SSH 接入。")

    @app.post("/api/v2/enroll-windows-ssh", response_model=ConnectionStatus, status_code=201)
    async def enroll_windows(body: WindowsEnrollment, request: Request):
        identity = require(request)
        endpoint = body.address, body.port
        key = registry.windows_key(endpoint)
        if body.confirmationId is not None:
            require_first_use(identity)
            if direct_hosts.configured_pin(endpoint)[0] or direct_hosts.get(endpoint):
                raise HTTPException(403, "该地址已有独立的 SSH 主机信任配置，请核对配置。")
            key = first_use.confirm(
                identity, endpoint, body.windowsUser, body.confirmationId, key, windows=True
            )
        if not key:
            raise HTTPException(403, "此 SSH 主机未配置为可信 Windows 主机。")
        try:
            binding = ApprovedSSHBinding.windows_default(body.address, body.port, body.windowsUser, key)
        except ValueError:
            raise HTTPException(422, "请填写运行 Codex 的 Windows 本地账户名。") from None
        return await verify_enrollment(identity, body, binding)

    async def verify_enrollment(identity, body, binding):
        try:
            label = registry.label(body.label)
            credential = await connections.supplied_credential(identity, body.credential)
        except ConnectionLimit as exc:
            raise HTTPException(429, str(exc)) from None
        except ValueError:
            raise HTTPException(422, "请检查 SSH 用户、OpenSSH Ed25519 私钥及解密口令。") from None
        remember = None
        if isinstance(body.credential, PasswordConnect) and body.credential.remember:
            try:
                vault = CredentialVault(registry, read_vault_key(directory))
            except VaultUnavailable:
                raise HTTPException(503, "加密凭据库不可用，无法记住 SSH 密码。") from None

            def remember(db, target):
                prepared = vault.prepare_password(db, identity, target, credential.secret, enrollment=True)
                vault.commit_password(db, identity, target, prepared)

        try:
            target, catalog_empty = await connections.enroll(
                identity, binding, label, credential, str(body.credential.operationId), remember=remember
            )
        except ConnectionLimit as exc:
            raise HTTPException(429, str(exc)) from None
        except (PermissionError, KeyError):
            raise HTTPException(403, "授权已变化，请重新登录。") from None
        except ValueError:
            raise HTTPException(409, "此环境已登记或不可用，请在环境列表核对。") from None
        except TransportFailure as exc:
            log.info("SSH enrollment verification failed (%s)", exc.code)
            messages = {
                "ssh_host_identity": "SSH 主机指纹不匹配，请核对可信主机配置。",
                "ssh_authentication": "SSH 认证失败，请核对密码或私钥。",
                "ssh_socket_unavailable": "SSH 认证成功，但无法访问 Codex 控制 Socket，请检查后台和路径权限。",
                "ssh_daemon_start_failed": "SSH 已认证，但自动启动 Codex 共享后台后仍无法打开默认 Socket，请核对 CLI 和后台状态。",
                "authorization_changed": "环境授权已变化，请重新登录后验证。",
                "ssh_windows_proxy_unavailable": "SSH 已认证，但 Windows Codex 代理不可用。请检查 Codex CLI、同账号后台和默认控制 Socket。",
                "ssh_windows_codex_unavailable": "SSH 已认证，但该账号的 SSH 环境无法运行 cmd.exe /d /c codex --version。请检查 Codex CLI 安装和 SSH 的 PATH。",
                "ssh_windows_daemon_unverified": "SSH 能运行 Codex CLI，但默认后台状态查询失败。请核对 CLI 版本、运行 Codex 的 Windows 账号和 CODEX_HOME。",
                "ssh_windows_daemon_start_failed": "已尝试启动 Windows Codex 共享后台，但后台未就绪。请用同一账号在非管理员 PowerShell 中检查 Codex 后台。",
                "ssh_windows_proxy_handshake": "Windows 默认 Codex 后台可以访问，但通过 SSH 的代理握手失败。请检查 SSH 默认 Shell 的输出及 Codex 代理兼容性。",
                "ssh_connection": "无法连接 SSH 服务，请核对主机、端口和网络。",
                "codex_handshake": "SSH 已认证，但 Codex Socket 握手失败。",
                "codex_initialize_timeout": "Codex 初始化超时，请确认目标后台正常。",
                "codex_initialize_failed": "SSH 已连接，但 Codex 初始化失败。",
                "codex_catalog_timeout": "Codex 已初始化，但读取会话目录超时。",
                "codex_catalog_rejected": "目标 Codex 未接受会话目录查询，请检查 CLI 版本。",
                "codex_account_changed": "Codex 账号状态持续变化，请稍后再连接。",
                "codex_connection_lost": "Codex 连接在验证期间断开，请检查目标后台。",
            }
            raise HTTPException(409, messages.get(exc.code, "Codex 连接验证失败。")) from None
        except Conflict:
            raise
        except (RpcError, TimeoutError, OSError):
            log.info("SSH enrollment verification failed (overall_timeout_or_conflict)")
            raise HTTPException(409, "连接验证未完成，请检查目标 SSH 和 Codex 后台后重试。") from None
        registry.repo.audit(identity, "target.self_enroll", "success", target)
        return {**connections.status(identity, target), "catalogEmpty": catalog_empty}

    @app.get("/api/v2/approved-bindings", response_model=ApprovalList)
    async def approvals(request: Request):
        return {"items": registry.available(require(request))}

    @app.post("/api/v2/targets", response_model=TargetView)
    async def claim(body: ClaimBody, request: Request):
        identity = require(request)
        try:
            target = registry.claim(identity, body.approvalId)
        except ValueError:
            raise HTTPException(409, "已达到环境数量上限。") from None
        registry.repo.audit(identity, "target.claim", "success", target)
        return connections.target_views(identity, target)[0]

    @app.get("/api/v2/environment-requests", response_model=EnvironmentRequestList)
    async def proposals(request: Request):
        return {"items": registry.requests(require(request))}

    @app.post("/api/v2/environment-requests", response_model=EnrollmentResult)
    async def propose(body: EnvironmentBody, request: Request):
        identity = require(request)
        if registry.direct_hosts is not None:
            raise HTTPException(409, "请通过 SSH 验证并直接连接运行环境。")
        try:
            endpoint = SSHEndpoint(body.address, body.port, body.linuxUser, body.socketPath)
            label = registry.label(body.label)
        except ValueError:
            raise HTTPException(422, "请检查名称、IP 地址、SSH 用户和 Socket 绝对路径。") from None
        try:
            result = registry.request(identity, label, endpoint)
        except ValueError:
            raise HTTPException(409, "已达到登记数量上限。") from None
        registry.repo.audit(
            identity, "environment.request", "success", result["requestId"] or result["approvalId"]
        )
        return result

    @app.delete("/api/v2/environment-requests/{request_id}", response_model=AcceptedResponse)
    async def cancel(request_id: str, request: Request):
        identity = require(request)
        registry.cancel_request(identity, request_id)
        registry.repo.audit(identity, "environment.cancel", "success", request_id)
        return {"accepted": True}
