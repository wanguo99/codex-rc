"""Authenticated environment registration. Proposals never initiate SSH discovery."""

from fastapi import HTTPException, Request

from ..schemas import AcceptedResponse
from ..domain import Conflict
from ..transport import TransportFailure
from ..rpc import RpcError
from .runtime import ConnectionLimit
from .registry import TargetRegistry
from .schemas import (
    ApprovalList,
    ClaimBody,
    EnrollmentResult,
    EnvironmentBody,
    EnvironmentRequestList,
    TargetView,
    EnrollmentPolicy,
    SelfEnrollment,
    ConnectionStatus,
)
from .ssh_connector import ApprovedSSHBinding, SSHEndpoint


def install_environment_routes(app, registry: TargetRegistry, require, connections, trusted_hosts):
    @app.get("/api/v2/enrollment-policy", response_model=EnrollmentPolicy)
    async def policy(request: Request):
        require(request)
        return {"selfService": bool(trusted_hosts)}

    @app.post("/api/v2/enroll-ssh", response_model=ConnectionStatus, status_code=201)
    async def enroll(body: SelfEnrollment, request: Request):
        identity = require(request, recent=True)
        key = trusted_hosts.get((body.address, body.port))
        if not key:
            raise HTTPException(403, "此 SSH 主机不在部署的可信主机范围内。") from None
        try:
            label = registry.label(body.label)
            binding = ApprovedSSHBinding(
                body.address,
                body.port,
                body.linuxUser,
                f"/home/{body.linuxUser}/.codex/app-server-control/app-server-control.sock",
                key,
            )
            credential = await connections.supplied_credential(identity, body.credential)
        except ConnectionLimit:
            raise HTTPException(429, "私钥验证次数达到上限，请稍后再试。") from None
        except ValueError:
            raise HTTPException(422, "请检查 SSH 用户、OpenSSH Ed25519 私钥及解密口令。") from None
        try:
            target = await connections.enroll(
                identity, binding, label, credential, str(body.credential.operationId)
            )
        except ConnectionLimit:
            raise HTTPException(429, "验证次数或并发连接达到上限，请稍后重试。") from None
        except (PermissionError, KeyError):
            raise HTTPException(403, "授权已变化，请重新登录。") from None
        except ValueError:
            raise HTTPException(409, "此环境已登记或不可用，请在环境列表核对。") from None
        except TransportFailure as exc:
            messages = {
                "ssh_host_identity": "SSH 主机指纹不匹配，请核对可信主机配置。",
                "ssh_authentication": "SSH 认证失败，请核对密码或私钥。",
                "ssh_socket_unavailable": "SSH 认证成功，但无法访问 Codex 控制 Socket，请检查后台和路径权限。",
                "ssh_connection": "无法连接 SSH 服务。",
            }
            raise HTTPException(409, messages.get(exc.code, "Codex 连接验证失败。")) from None
        except (Conflict, RpcError, TimeoutError, OSError):
            raise HTTPException(409, "Codex 连接验证失败或超时。") from None
        registry.repo.audit(identity, "target.self_enroll", "success", target)
        return connections.status(identity, target)

    @app.get("/api/v2/approved-bindings", response_model=ApprovalList)
    async def approvals(request: Request):
        return {"items": registry.available(require(request))}

    @app.post("/api/v2/targets", response_model=TargetView)
    async def claim(body: ClaimBody, request: Request):
        identity = require(request, recent=True)
        try:
            target = registry.claim(identity, body.approvalId)
        except ValueError:
            raise HTTPException(409, "已达到环境数量上限。") from None
        registry.repo.audit(identity, "target.claim", "success", target)
        return registry.repo.targets(identity, target)[0]

    @app.get("/api/v2/environment-requests", response_model=EnvironmentRequestList)
    async def proposals(request: Request):
        return {"items": registry.requests(require(request))}

    @app.post("/api/v2/environment-requests", response_model=EnrollmentResult)
    async def propose(body: EnvironmentBody, request: Request):
        identity = require(request, recent=True)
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
        identity = require(request, recent=True)
        registry.cancel_request(identity, request_id)
        registry.repo.audit(identity, "environment.cancel", "success", request_id)
        return {"accepted": True}
