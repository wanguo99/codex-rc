"""Only explicitly enrolled administrators can queue a fixed GitHub release."""

import os
import subprocess
from typing import Literal
from uuid import UUID

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

from . import update_state as state
from .schemas import StrictBody
from .web_identity import authorized_session


class UpdatePreferences(StrictBody):
    source: Literal["github", "local"] = "github"
    period: Literal["daily", "weekly", "monthly", "off"]
    strategy: Literal["notify", "ignore", "auto"]
    channel: Literal["stable", "preview"]
    revision: UUID | None
    confirmAutomatic: StrictBool = False


class UpdateRequest(StrictBody):
    operationId: UUID
    action: Literal["check", "install", "configure"]
    settings: UpdatePreferences | None = None
    target: str | None = Field(None, max_length=48)


class UpdateStatus(BaseModel):
    source: Literal["github", "local"] = "github"
    localAvailable: bool = False
    localCommit: str | None = None
    period: Literal["daily", "weekly", "monthly", "off"] = "daily"
    strategy: Literal["notify", "ignore", "auto"] = "notify"
    revision: str | None = None
    managed: bool = False
    configurable: bool = True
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
    installPhase: Literal["queued", "downloading", "verifying", "installing", "restarting"] | None = None
    downloadedBytes: int | None = None
    totalBytes: int | None = None
    operationId: str | None
    error: str | None


def enabled(directory, identity, notices=None):
    if notices is not None and notices.available():
        return identity.platform_role == "admin"
    return identity.platform_role == "admin" and identity.user_id in state.policy(directory).get("admins", [])


def wake_updater():
    """Start the fixed owner unit outside the database and job locks. The timer covers bus failure."""
    runtime = f"/run/user/{os.geteuid()}"
    try:
        subprocess.run(
            ["/usr/bin/systemctl", "--user", "--no-block", "start", "codex-rc-update.service"],
            env={"XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        # The durable operation remains available to the existing timer. Never resubmit.
        return


def install_update_routes(app, repo, require, directory, notices=None):
    @app.get("/api/v2/admin/updates", response_model=UpdateStatus)
    async def status(request: Request):
        actor = require(request, admin=True)
        if not enabled(directory, actor, notices):
            raise HTTPException(403, "未授权管理服务更新。")
        if notices is not None and notices.available():
            return notices.view()
        return state.view(directory)

    @app.post("/api/v2/admin/updates", response_model=UpdateStatus, status_code=202)
    async def submit(request: Request, body: UpdateRequest, tasks: BackgroundTasks):
        actor = require(request, admin=True)
        with repo.db(write=True) as db:
            if not enabled(directory, actor, notices) or not authorized_session(db, actor, admin=True):
                raise HTTPException(403, "未授权管理服务更新。")
            portable = notices is not None and notices.available()
            if body.action == "configure":
                if body.settings is None or body.target is not None:
                    raise HTTPException(422, "缺少更新策略。")
                try:
                    state.save_preferences(
                        directory,
                        not portable,
                        actor,
                        body.settings.model_dump(mode="json"),
                        str(body.operationId),
                    )
                except BlockingIOError:
                    raise HTTPException(409, "更新任务进行中或设置已变更，请重新读取。") from None
                except ValueError:
                    raise HTTPException(409, "此安装不支持所选策略，或缺少自动升级确认。") from None
                if portable:
                    notices.reload()
                    return notices.view()
                return state.view(directory)
            if body.settings is not None:
                raise HTTPException(422, "检查与安装不能修改策略。")
            if portable:
                if body.action != "check" or body.target is not None:
                    raise HTTPException(403, "此安装仅支持检查版本。")
            else:
                status, created = enqueue(actor, body)
                if created:
                    tasks.add_task(wake_updater)
                return status
        try:
            return await notices.check(str(body.operationId))
        except BlockingIOError:
            raise HTTPException(409, "检查过于频繁或 GitHub 暂时限流，请稍后再试。") from None

    def enqueue(actor, body):
        try:
            return state.enqueue(directory, actor, body.action, body.target, str(body.operationId))
        except BlockingIOError:
            raise HTTPException(409, "更新任务处理中或刚提交，请稍后再试。") from None
        except ValueError:
            raise HTTPException(409, "候选版本已变化，请重新检查。") from None
