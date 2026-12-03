"""Authenticated environment registration. Proposals never initiate SSH discovery."""

from fastapi import HTTPException, Request

from ..schemas import AcceptedResponse
from .registry import TargetRegistry
from .schemas import (
    ApprovalList,
    ClaimBody,
    EnrollmentResult,
    EnvironmentBody,
    EnvironmentRequestList,
    TargetView,
)
from .ssh_connector import SSHEndpoint


def install_environment_routes(app, registry: TargetRegistry, require):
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
