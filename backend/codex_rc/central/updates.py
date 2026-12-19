"""Only explicitly enrolled administrators can queue a fixed GitHub release."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from . import update_state as state
from .schemas import StrictBody
from .web_identity import authorized_session


class UpdateRequest(StrictBody):
    operationId: UUID
    action: Literal["check", "install"]
    target: str | None = Field(None, max_length=48)


class UpdateStatus(BaseModel):
    latest: str | None
    currentCommit: str | None
    channel: Literal["stable", "preview"]
    checkedAt: float | None
    installable: bool
    state: Literal[
        "idle",
        "queued",
        "checking",
        "downloading",
        "verifying",
        "switching",
        "completed",
        "failed",
        "rolledBack",
        "interrupted",
    ]
    operationId: str | None
    error: str | None


def enabled(directory, identity):
    return identity.platform_role == "admin" and identity.user_id in state.policy(directory).get("admins", [])


def install_update_routes(app, repo, require, directory):
    @app.get("/api/v2/admin/updates", response_model=UpdateStatus)
    async def status(request: Request):
        actor = require(request, admin=True)
        if not enabled(directory, actor):
            raise HTTPException(403, "未授权管理服务更新。")
        return state.view(directory)

    @app.post("/api/v2/admin/updates", response_model=UpdateStatus, status_code=202)
    async def submit(request: Request, body: UpdateRequest):
        actor = require(request, admin=True, recent=True)
        with repo.db(write=True) as db:
            if not enabled(directory, actor) or not authorized_session(db, actor, admin=True, recent=True):
                raise HTTPException(403, "未授权管理服务更新。")
            try:
                return state.enqueue(directory, actor, body.action, body.target, str(body.operationId))
            except BlockingIOError:
                raise HTTPException(409, "更新任务处理中或刚提交，请稍后再试。") from None
            except ValueError:
                raise HTTPException(409, "候选版本已变化，请重新检查。") from None
