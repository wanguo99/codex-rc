"""HTTP models and routes for owner-scoped target and thread operations."""

from __future__ import annotations

import asyncio
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema
from typing import Annotated

from ..message_limits import MAXIMUM
from ..domain import StaleScope, Conflict, ThreadState
from ..goal_files import DIRECT_LIMIT, FILE_LIMIT, is_reference
from ..rpc import RpcError
from ..lifecycle import Lifecycle
from ..schemas import ThreadSummary
from .schemas import StrictBody
from .catalog import TargetReadUnavailable, read_while_connected
from .interaction_claims import context_version
from .operation_batches import BatchLedger
from .operation_execution import OperationExecutor
from .goal_start import GoalStart
from .project_files import DIRECTORY_PATTERN, project_directory_version
from .operation_journal import OperationRefused


class OperationBody(StrictBody):
    operationId: UUID
    connectionEpoch: str = Field(min_length=1, max_length=128)


class PlanToolView(BaseModel):
    targetId: str
    epoch: str
    enabled: bool | None
    effective: bool | None
    writable: bool
    reason: Literal["unsupported", "profile", "overridden", "unverified"] | None
    revision: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    pendingOperationId: str | None = None


class PlanReleaseView(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    state: Literal["ready", "busy", "pending", "goal", "waiting", "unavailable", "unsaved"]
    enabled: bool | None
    revision: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    pendingOperationId: str | None = None


class ConfirmedPlanOperation(OperationBody):
    expectedRevision: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("请明确确认本次计划工具操作。")
        return value


class PlanToolBody(ConfirmedPlanOperation):
    enabled: bool = Field(strict=True)


class PlanReleaseBody(ConfirmedPlanOperation):
    pass


MAX_FILE_BYTES = MAXIMUM.text_file_bytes


class TextAttachmentBody(StrictBody):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    content: str = Field(min_length=1, max_length=MAX_FILE_BYTES)

    @field_validator("name")
    @classmethod
    def validate_name(cls, name: str) -> str:
        if any(char in "/\\" or ord(char) < 32 or ord(char) == 127 for char in name):
            raise ValueError("附件文件名无效。")
        return name

    @field_validator("content")
    @classmethod
    def validate_content(cls, content: str) -> str:
        if not content.strip() or any(
            (ord(char) < 32 and char not in "\t\n\r") or ord(char) == 127 for char in content
        ):
            raise ValueError("请选择非空的 UTF-8 文本文件。")
        return content


class MessageBody(OperationBody):
    followCurrent: bool = Field(
        default=False,
        strict=True,
        exclude_if=lambda value: not value,
        description="Opt into ordered delivery behind another RC message. Requires inputVersion. A verified overlapping send may follow its predecessor into the current turn.",
    )
    inputVersion: str | None = Field(
        default=None,
        pattern="^[0-9a-f]{64}$",
        exclude_if=lambda value: value is None,
        description="Optional device-bound input snapshot including the observed collaboration mode. Omission preserves the original checks.",
    )
    text: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=0, max_length=MAXIMUM.message_chars),
        Field(description="May be empty after trimming only when at least one image is attached."),
    ]
    expectedTurnId: str | None = Field(max_length=128)
    images: list[Annotated[str, StringConstraints(max_length=1_350_000)]] = Field(
        default_factory=list, max_length=MAXIMUM.image_count
    )
    # Omit an empty list from the operation fingerprint so previously accepted IDs still match.
    files: list[TextAttachmentBody] = Field(
        default_factory=list, max_length=MAXIMUM.file_count, exclude_if=lambda files: not files
    )

    @model_validator(mode="after")
    def require_message(self):
        if self.followCurrent and not self.inputVersion:
            raise ValueError("多端串行发送需要当前输入版本。")
        if not self.text and not self.images:
            raise ValueError("请输入文字或添加图片。")
        return self

    @field_validator("files")
    @classmethod
    def validate_file_size(cls, files: list[TextAttachmentBody]) -> list[TextAttachmentBody]:
        if cls.file_size(files) > MAX_FILE_BYTES:
            raise ValueError("文件附件合计超过 1 MiB。")
        return files

    @staticmethod
    def file_size(files: list[TextAttachmentBody]) -> int:
        try:
            return sum(len(file.content.encode("utf-8")) + len(file.name.encode("utf-8")) for file in files)
        except UnicodeEncodeError:
            raise ValueError("附件必须使用 UTF-8 编码。") from None


class InterruptBody(OperationBody):
    expectedTurnId: str = Field(min_length=1, max_length=128)


class InteractionBody(OperationBody):
    contextVersion: str = Field(pattern=r"^[0-9a-f]{64}$")
    dismiss: bool = Field(
        default_factory=bool,
        strict=True,
        exclude_if=lambda value: not value,
        description="Close one RC async question without answering. Use its dismissVersion as contextVersion.",
    )
    choice: Literal["accept", "acceptForSession", "acceptAlways", "decline", "cancel"] | None = None
    answers: (
        dict[
            Annotated[str, StringConstraints(min_length=1, max_length=128)],
            Annotated[
                list[Annotated[str, StringConstraints(min_length=1, max_length=8000)]],
                Field(min_length=1, max_length=1),
            ],
        ]
        | None
    ) = Field(default=None, max_length=32)


class CreateBody(OperationBody):
    cwd: str = Field(min_length=1, max_length=4096)
    directoryToken: str | None = Field(
        default=None, min_length=1, max_length=128, exclude_if=lambda token: token is None
    )


class RenameBody(OperationBody):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    archived: bool = False


class DeleteBody(OperationBody):
    confirmId: str = Field(min_length=1, max_length=128)
    archived: bool = False

    savedSideChatIds: list[Annotated[str, Field(min_length=1, max_length=128)]] = Field(
        default_factory=list, max_length=20
    )

    @model_validator(mode="after")
    def distinct_side_chats(self):
        ids = self.savedSideChatIds
        if len(ids) != len(set(ids)) or self.confirmId in ids:
            raise ValueError("侧聊确认列表无效。")
        return self


class DeleteReferenceView(BaseModel):
    threadId: str
    title: str | None
    relation: Literal["self", "attached", "fork", "descendant"]
    status: Literal["idle", "active", "notLoaded"]
    persistent: bool
    canInclude: bool


class DeleteDiagnosticsView(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    reason: Literal["active_references", "attached_dependency", "occupied_elsewhere", "unverifiable"] | None
    activeReferenceCount: int | None = Field(ge=0)
    truncated: bool
    items: list[DeleteReferenceView]


class GoalBody(OperationBody):
    change: Literal["create", "edit", "pause", "resume", "clear"]
    replaceIfIdle: Literal[True] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None,
        exclude_if=lambda value: value is None,
        description="Only for a versioned edit of an active goal on an idle thread. Does not start a turn.",
    )
    creationMode: Literal["paused", "start"] | None = Field(
        None,
        exclude_if=lambda value: value is None,
        description="Explicit paused creation or activation with one guarded idle-only start. Omit for native behavior.",
    )
    expectedUpdatedAt: int | None = Field(None, ge=0, strict=True)
    # Keep operation fingerprints unchanged for clients predating goal revisions.
    expectedRevision: str | None = Field(
        None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    expectedModeRevision: str | None = Field(
        None, pattern=r"^[0-9a-f]{32}$", exclude_if=lambda value: value is None
    )
    expectedProposalRevision: str | None = Field(
        None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    expectedSwitchRevision: str | None = Field(
        None, pattern=r"^[0-9a-f]{32}$", exclude_if=lambda value: value is None
    )
    objective: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=FILE_LIMIT)] | None
    ) = None
    useAttachment: bool | None = Field(
        None,
        strict=True,
        exclude_if=lambda value: value is None,
        description="仅目标超过 4000 字符时必须明确传 true，确认在目标机保存完整目标附件。",
    )

    @field_validator("replaceIfIdle", mode="before")
    @classmethod
    def explicit_replacement(cls, value):
        if value is not True:
            raise ValueError("重新制定目标时请明确确认。")
        return value

    @model_validator(mode="after")
    def validate_change(self):
        if self.replaceIfIdle and (
            self.change != "edit" or not self.expectedRevision or self.expectedUpdatedAt is None
        ):
            raise ValueError("重新制定目标须核对原目标版本。")
        if "creationMode" in self.model_fields_set and (self.change != "create" or not self.creationMode):
            raise ValueError("仅创建目标时可选择启动方式。")
        proof = {"expectedModeRevision", "expectedProposalRevision", "expectedSwitchRevision"}
        if proof & self.model_fields_set and (
            self.change != "create"
            or not self.expectedModeRevision
            or not self.expectedProposalRevision
            or ("expectedSwitchRevision" in self.model_fields_set and not self.expectedSwitchRevision)
        ):
            raise ValueError("按计划开工须核对方案和会话模式。")
        if self.change == "create" and "expectedRevision" in self.model_fields_set:
            raise ValueError("创建目标时不能指定已有版本。")
        if (self.change in ("create", "edit")) != (self.objective is not None) or (
            self.change == "create"
        ) != (self.expectedUpdatedAt is None):
            raise ValueError("目标操作参数不匹配。")
        if self.objective and ("\0" in self.objective or is_reference(self.objective)):
            raise ValueError("请填写目标正文。")
        if self.objective and len(self.objective) > DIRECT_LIMIT:
            if self.useAttachment is not True:
                raise ValueError("请确认在目标机保存完整目标附件。")
        elif "useAttachment" in self.model_fields_set:
            raise ValueError("此目标操作不需要附件。")
        return self


class SettingsBody(OperationBody):
    permissions: str | None = Field(default=None, min_length=1, max_length=150)
    model: str | None = Field(default=None, min_length=1, max_length=150)
    effort: str | None = Field(default=None, min_length=1, max_length=80)
    serviceTier: str | None = Field(default=None, max_length=80)
    collaborationMode: Literal["default", "plan"] | None = None
    expectedModeRevision: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    expectedProposalRevision: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_mode(self):
        fields = self.model_fields_set - {"operationId", "connectionEpoch"}
        mode_fields = {"collaborationMode", "expectedModeRevision", "expectedProposalRevision"}
        if fields & mode_fields and (
            fields - mode_fields
            or not self.collaborationMode
            or not self.expectedModeRevision
            or (
                "expectedProposalRevision" in fields
                and (self.collaborationMode != "default" or not self.expectedProposalRevision)
            )
        ):
            raise ValueError("请单独切换已核对的会话模式。")
        return self

    def intent(self):
        # Version the old, ambiguous fingerprint. Omission and an explicit
        # null service tier produce different native requests.
        return {
            "version": 2,
            "operationId": str(self.operationId),
            "connectionEpoch": self.connectionEpoch,
            "settings": self.model_dump(exclude_unset=True, exclude={"operationId", "connectionEpoch"}),
        }


class DeleteBlockView(BaseModel):
    reason: Literal[
        "active_references", "occupied_elsewhere", "attached_dependency", "fork_dependency", "unverifiable"
    ]
    activeReferenceCount: int | None = Field(ge=0)


class OperationView(BaseModel):
    targetId: str
    threadId: str | None
    operationId: str
    action: Literal[
        "resume",
        "message",
        "interrupt",
        "interaction",
        "create",
        "rename",
        "archive",
        "unarchive",
        "delete",
        "settings",
        "permissions",
        "goal",
        "plan_tool",
        "plan_release",
        "queue_add",
        "queue_update",
        "queue_delete",
        "queue_reorder",
        "queue_start",
    ]
    state: Literal["submitting", "awaiting_confirmation", "confirmed", "rejected", "unknown"]
    updatedAt: float
    reviewed: bool
    deleteBlock: DeleteBlockView | None = None
    goalStart: Literal["observed", "sent", "skipped", "unknown"] | None = Field(
        None,
        exclude_if=lambda value: value is None,
        description="First create-and-start response only. The durable receipt covers the goal write.",
    )


class OperationList(BaseModel):
    items: list[OperationView]


class OperationHistory(OperationList):
    nextCursor: str | None = None


class BatchItem(StrictBody):
    threadId: str = Field(min_length=1, max_length=128)
    operationId: UUID
    archived: bool = Field(default=False, strict=True)


class BatchBody(StrictBody):
    batchId: UUID
    connectionEpoch: str = Field(min_length=1, max_length=128)
    action: Literal["archive", "unarchive", "delete"]
    confirmed: Literal[True]
    items: list[BatchItem] = Field(min_length=1, max_length=20)

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("请明确确认本批操作。")
        return value

    def operation(self, item):
        if self.action == "delete":
            return DeleteBody(
                operationId=item.operationId,
                connectionEpoch=self.connectionEpoch,
                confirmId=item.threadId,
                archived=item.archived,
            )
        return OperationBody(operationId=item.operationId, connectionEpoch=self.connectionEpoch)


class BatchResultItem(BaseModel):
    threadId: str
    operationId: str
    state: Literal[
        "confirmed", "rejected", "unknown", "submitting", "awaiting_confirmation", "pending", "skipped"
    ]
    reviewed: bool
    deleteBlock: DeleteBlockView | None = None


class BatchResult(BaseModel):
    targetId: str
    batchId: str
    action: Literal["archive", "unarchive", "delete"]
    epoch: str
    items: list[BatchResultItem]


class ControlView(BaseModel):
    projectDirectoryVersion: str | None = Field(
        default=None,
        pattern=DIRECTORY_PATTERN,
        description="Opaque precondition for the displayed project directory. Missing or null disables project uploads.",
    )
    serialMessages: bool = Field(
        default=False,
        description="Accepts followCurrent on versioned ordinary messages.",
    )
    inputVersion: str | None = Field(
        default=None,
        pattern="^[0-9a-f]{64}$",
        description="Opaque version of the input boundary and collaboration mode observed for an attached thread.",
    )
    quotaRecovery: Literal["waiting", "ready", "unavailable"] | None = None
    targetId: str
    epoch: str
    thread: ThreadSummary
    attachmentPending: bool = Field(
        description="For a separately verified loaded row, wait for discovery or attachment before offering manual retry. Never grants permission to write."
    )


class InteractionItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    key: str
    method: str
    approvalSource: Literal["subAgent"] | None = None
    contextVersion: str | None
    dismissVersion: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        exclude_if=lambda value: value is None,
        description="Only for closing this async question in RC. Cannot authorize an answer or approval.",
    )


class InteractionView(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    attached: bool
    pendingUncertain: bool
    needsAttention: bool
    pending: list[InteractionItem]


def write_endpoint(endpoint):
    """Identify this endpoint even when request validation prevents its invocation."""
    endpoint.operation_write = True
    return endpoint


class WriteError(HTTPException):
    def __init__(self, status, message, code="WRITE_REJECTED", *, refused=True):
        super().__init__(status, message)
        self.code = code
        self.refused = refused


def refusal_response(exc: OperationRefused):
    status, code = {
        "conflict": (409, "WRITE_REJECTED"),
        "busy": (429, "WRITE_BUSY"),
        "capacity": (503, "WRITE_CAPACITY"),
        "duplicate": (409, "OPERATION_ID_CONFLICT"),
        "identity": (409, "NATIVE_IDENTITY_UNAVAILABLE"),
        "stale": (409, "STALE_SCOPE"),
        "interaction": (409, "INTERACTION_CHANGED"),
    }[exc.reason]
    return WriteError(status, str(exc), code, refused=exc.reason != "duplicate")


def install_control_routes(app, connections, require, key, limits, executor: OperationExecutor, budget):
    journal = executor.journal
    batches = BatchLedger(journal, BatchBody)
    operation_scope = executor.scope

    async def execute(owner, target, thread, action, body, request_key=None, *, launch=None):
        target_action = action in {"create", "plan_tool"}
        if (target_action and thread != "") or (not target_action and not 1 <= len(thread) <= 128):
            raise WriteError(422, "会话 ID 无效。")
        try:
            return await executor.execute(owner, target, thread, action, body, request_key, launch=launch)
        except OperationRefused as exc:
            raise refusal_response(exc) from None

    async def read_plan(request, owner, target_id, epoch, *, thread_id=None):
        # Check ownership before joining the target's bounded read queue.
        # The executor rechecks the connection and owner after admission.
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        await budget.acquire_read(connections, owner, target_id)
        try:
            async with asyncio.timeout(25):
                operation = (
                    executor.plan_tool(owner, target_id, epoch)
                    if thread_id is None
                    else executor.plan_release(owner, target_id, thread_id, epoch)
                )
                return await read_while_connected(request, operation)
        except StaleScope:
            raise
        except Conflict:
            raise HTTPException(409, "无法核对当前连接或账号。") from None
        except (ConnectionError, TimeoutError, RpcError):
            resource = "计划工具设置" if thread_id is None else "原会话状态"
            raise TargetReadUnavailable(resource=resource) from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.get("/api/v2/targets/{target_id}/plan-tool", response_model=PlanToolView)
    async def plan_tool(target_id: str, request: Request, epoch: str = Query(min_length=1, max_length=128)):
        owner = require(request)
        if request.query_params.multi_items() != [("epoch", epoch)]:
            raise HTTPException(422, "仅读取指定连接的计划工具设置。")
        return await read_plan(request, owner, target_id, epoch)

    @app.patch("/api/v2/targets/{target_id}/plan-tool", response_model=OperationView)
    @write_endpoint
    async def set_plan_tool(target_id: str, body: PlanToolBody, request: Request):
        owner = require(request)
        if request.query_params:
            raise WriteError(422, "请勿传入其他配置参数。")
        return await execute(owner, target_id, "", "plan_tool", body)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/plan-release", response_model=PlanReleaseView)
    async def plan_release(
        target_id: str, thread_id: str, request: Request, epoch: str = Query(min_length=1, max_length=128)
    ):
        owner = require(request)
        if not 1 <= len(thread_id) <= 128 or request.query_params.multi_items() != [("epoch", epoch)]:
            raise HTTPException(422, "请指定当前会话和连接。")
        return await read_plan(request, owner, target_id, epoch, thread_id=thread_id)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/plan-release", response_model=OperationView)
    @write_endpoint
    async def release_subscription(target_id: str, thread_id: str, body: PlanReleaseBody, request: Request):
        owner = require(request)
        if request.query_params:
            raise WriteError(422, "请勿传入其他会话参数。")
        return await execute(owner, target_id, thread_id, "plan_release", body)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/control", response_model=ControlView)
    async def control(target_id: str, thread_id: str, request: Request):
        owner = require(request)
        return await read_while_connected(request, read_control(owner, target_id, thread_id))

    async def read_control(owner, target_id, thread_id):
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        await budget.acquire_read(connections, owner, target_id)
        try:
            entry = connections.reader(owner, target_id)
            epoch = entry.manager.epoch
            async with asyncio.timeout(25):
                scope = await entry.manager.read_scope(thread_id)
                retry_turn = scope.state.quota_retry_turn()
                recovery = await entry.usage.quota_recovery() if retry_turn else None
            entry.manager.validate_read(scope)
            if connections.reader(owner, target_id) is not entry or epoch != entry.manager.epoch:
                raise StaleScope("运行环境连接已变化。")
            return {
                "targetId": target_id,
                "epoch": epoch,
                "thread": scope.state.summary(),
                "projectDirectoryVersion": project_directory_version(key, connections, owner, entry, scope),
                "serialMessages": bool(scope.live and scope.state.facts().attached),
                "inputVersion": executor.input_version(owner, target_id, entry.manager, scope.state)
                if scope.live and scope.state.facts().attached
                else None,
                "attachmentPending": entry.manager.attachment_pending(scope),
                "quotaRecovery": recovery if retry_turn == scope.state.quota_retry_turn() else None,
            }
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError) as exc:
            raise TargetReadUnavailable(failure=exc) from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/resume", response_model=OperationView)
    @write_endpoint
    async def resume(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "resume", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/messages", response_model=OperationView)
    @write_endpoint
    async def message(target_id: str, thread_id: str, body: MessageBody, request: Request):
        owner = require(request)
        if (
            len(body.text) > limits.message_chars
            or len(body.images) > limits.image_count
            or len(body.files) > limits.file_count
            or body.file_size(body.files) > limits.text_file_bytes
            or any(
                len(image.partition(",")[2].rstrip("=")) * 3 // 4 > limits.image_source_bytes
                for image in body.images
            )
        ):
            raise HTTPException(422, "消息或附件超过当前服务限制。")
        return await execute(owner, target_id, thread_id, "message", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/interrupt", response_model=OperationView)
    @write_endpoint
    async def interrupt(target_id: str, thread_id: str, body: InterruptBody, request: Request):
        return await execute(require(request), target_id, thread_id, "interrupt", body)

    @app.post("/api/v2/targets/{target_id}/threads", response_model=OperationView)
    @write_endpoint
    async def create_thread(target_id: str, body: CreateBody, request: Request):
        return await execute(require(request), target_id, "", "create", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/rename", response_model=OperationView)
    @write_endpoint
    async def rename(target_id: str, thread_id: str, body: RenameBody, request: Request):
        return await execute(require(request), target_id, thread_id, "rename", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/archive", response_model=OperationView)
    @write_endpoint
    async def archive(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "archive", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/unarchive", response_model=OperationView)
    @write_endpoint
    async def unarchive(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "unarchive", body)

    @app.get(
        "/api/v2/targets/{target_id}/threads/{thread_id}/delete-diagnostics",
        response_model=DeleteDiagnosticsView,
    )
    async def delete_diagnostics(
        target_id: str,
        thread_id: str,
        request: Request,
        epoch: str = Query(min_length=1, max_length=128),
        archived: bool = False,
    ):
        owner = require(request)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        if not 1 <= len(thread_id) <= 128:
            raise HTTPException(422, "会话 ID 无效。")
        await budget.acquire_read(connections, owner, target_id)
        try:
            entry = connections.reader(owner, target_id)
            if entry.manager.epoch != epoch:
                raise StaleScope("运行环境连接已变化。")
            async with asyncio.timeout(25):
                scope = await operation_scope(owner, target_id, reconcile=False, report_unavailable=True)
                if not scope.account or scope.epoch != epoch:
                    raise StaleScope("无法核验当前账号。")
                result = await Lifecycle(entry.manager).delete_diagnostics(thread_id, archived)
                verified = await operation_scope(owner, target_id, reconcile=False, report_unavailable=True)
                if (
                    verified != scope
                    or connections.reader(owner, target_id) is not entry
                    or entry.manager.epoch != epoch
                ):
                    raise StaleScope("运行环境连接已变化。")
                return {"targetId": target_id, "threadId": thread_id, "epoch": epoch, **result}
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.delete("/api/v2/targets/{target_id}/threads/{thread_id}", response_model=OperationView)
    @write_endpoint
    async def delete_thread(target_id: str, thread_id: str, body: DeleteBody, request: Request):
        owner = require(request)
        if body.confirmId != thread_id:
            raise WriteError(422, "删除确认与会话 ID 不一致。")
        return await execute(owner, target_id, thread_id, "delete", body)

    @app.patch("/api/v2/targets/{target_id}/threads/{thread_id}/goal", response_model=OperationView)
    @write_endpoint
    async def goal(target_id: str, thread_id: str, body: GoalBody, request: Request):
        owner = require(request)
        launch = GoalStart() if body.creationMode == "start" else None
        receipt = await execute(owner, target_id, thread_id, "goal", body, launch=launch)
        if launch and launch.state is not None and receipt["state"] == "confirmed":
            receipt["goalStart"] = await launch.finish(
                executor, owner, target_id, thread_id, body, MessageBody, limits.message_chars
            )
        return receipt

    @app.patch("/api/v2/targets/{target_id}/threads/{thread_id}/settings", response_model=OperationView)
    @write_endpoint
    async def settings(target_id: str, thread_id: str, body: SettingsBody, request: Request):
        owner = require(request)
        fields = body.intent()["settings"]
        if "permissions" in fields:
            if len(fields) != 1 or not body.permissions:
                raise WriteError(422, "请单独选择有效权限模式。")
            action = "permissions"
        else:
            if not fields or fields.get("model", "x") is None or fields.get("effort", "x") is None:
                raise WriteError(422, "请选择有效的模型设置。")
            action = "settings"
        return await execute(owner, target_id, thread_id, action, body)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/interactions", response_model=InteractionView)
    async def interactions(target_id: str, thread_id: str, request: Request):
        """Temporary loss of verified request details returns 503 TARGET_READ_UNAVAILABLE
        without answer versions. A confirmed missing thread returns 404."""
        owner = require(request)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        if not 1 <= len(thread_id) <= 128:
            raise HTTPException(422, "会话 ID 无效。")
        await budget.acquire_read(connections, owner, target_id)
        try:
            entry = connections.reader(owner, target_id)
            manager = entry.manager
            epoch = manager.epoch
            async with asyncio.timeout(25):
                await Lifecycle(manager).find(thread_id, False)
                if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                    raise StaleScope("运行环境连接已变化。")
                state = manager.states.get(thread_id)
                # The current account's catalog still contains this thread.
                # A quarantined scan cannot supply actionable request details.
                if state and state.stale_until is not None:
                    raise TargetReadUnavailable()
                attached = bool(
                    state and state.attached and state.metadata.get("status", {}).get("type") != "notLoaded"
                )
                if not attached and not (
                    state
                    and state.plan_release_until
                    and thread_id in manager.verified
                    and state.stale_until is None
                ):
                    # A read never resumes or subscribes to a thread. The
                    # browser can explicitly request the existing resume action.
                    meta = await Lifecycle.metadata(entry.rpc, thread_id)
                    if not manager.eligible(meta):
                        raise KeyError(thread_id)
                    state = ThreadState(thread_id, meta)
                if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                    raise StaleScope("运行环境连接已变化。")
                pending = []
                if attached and thread_id not in manager.verified:
                    raise TargetReadUnavailable()
                if attached and manager.require(thread_id) is not state:
                    raise KeyError(thread_id)
                if attached and state.pending:
                    try:
                        await manager.recover_approval_contexts(state)
                    except Conflict:
                        # A scan can quarantine this exact thread while its
                        # approval item is loading. Preserve real scope changes.
                        if (
                            state.stale_until is not None
                            and manager.states.get(thread_id) is state
                            and manager.epoch == epoch
                            and connections.reader(owner, target_id) is entry
                        ):
                            raise TargetReadUnavailable() from None
                        raise
                    if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                        raise StaleScope("运行环境连接已变化。")
                if attached and (state.pending or state.async_pending):
                    # A transient native identity failure is not proof of a
                    # missing request. Do not issue any answer versions.
                    scope = await operation_scope(owner, target_id, report_unavailable=True)
                    if state.stale_until is not None:
                        raise TargetReadUnavailable()
                    if (
                        not scope.account
                        or scope.epoch != epoch
                        or manager.require(thread_id) is not state
                        or thread_id not in manager.verified
                    ):
                        raise KeyError(thread_id)
                    for item in state.public_pending():
                        version = context_version(key, owner, target_id, scope, state, item)
                        dismiss = (
                            context_version(key, owner, target_id, scope, state, item, dismiss=True)
                            if item["key"] in state.async_pending
                            else None
                        )
                        pending.append({**item, "contextVersion": version, "dismissVersion": dismiss})
                summary = state.summary()
                return {
                    "targetId": target_id,
                    "threadId": thread_id,
                    "epoch": epoch,
                    "attached": attached,
                    "pendingUncertain": summary["pendingUncertain"],
                    "needsAttention": summary["needsAttention"],
                    "pending": pending,
                }
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.post(
        "/api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses",
        response_model=OperationView,
    )
    @write_endpoint
    async def answer(
        target_id: str, thread_id: str, request_key: UUID, body: InteractionBody, request: Request
    ):
        owner = require(request)
        if sum((body.choice is not None, body.answers is not None, body.dismiss)) != 1:
            raise WriteError(422, "请仅提交一项操作，选择审批、回答问题或关闭异步提问。")
        return await execute(owner, target_id, thread_id, "interaction", body, str(request_key))

    @app.post("/api/v2/targets/{target_id}/batch", response_model=BatchResult)
    @write_endpoint
    async def batch(target_id: str, body: BatchBody, request: Request):
        """Only interaction replies can await confirmation. A batch receipt must identify its
        original device and consistent members. Unverifiable replays return 404 without
        redispatch."""
        owner = require(request)
        entry = connections.reader(owner, target_id)
        ids = {item.operationId for item in body.items}
        if (
            len({item.threadId for item in body.items}) != len(body.items)
            or len(ids) != len(body.items)
            or body.batchId in ids
        ):
            raise WriteError(422, "批量项目或操作 ID 重复。")
        if (body.action == "archive" and any(i.archived for i in body.items)) or (
            body.action == "unarchive" and not all(i.archived for i in body.items)
        ):
            raise WriteError(422, "归档状态与批量操作不一致。")
        with journal.execution() as executor_id:
            return await run_batch(owner, target_id, entry, body, executor_id)

    async def run_batch(owner, target_id, entry, body, executor_id):
        await journal.recovery.verify_storage()
        scope = await operation_scope(owner, target_id)
        try:
            reservation = await journal.writer.run(
                batches.reserve, owner, target_id, body, scope, executor_id
            )
        except OperationRefused as exc:
            raise refusal_response(exc) from None
        if reservation is None:
            return batches.record(
                owner, target_id, str(body.batchId), await operation_scope(owner, target_id)
            )
        rejected = None
        try:
            deadline = monotonic() + 45
            for index, item in enumerate(body.items):
                if monotonic() >= deadline:
                    break
                if connections.reader(owner, target_id) is not entry or entry.manager.epoch != scope.epoch:
                    raise StaleScope("环境连接已变化。")
                try:
                    result = await executor.execute(
                        owner,
                        target_id,
                        item.threadId,
                        body.action,
                        body.operation(item),
                        batch=reservation,
                        scope=scope if index == 0 else None,
                    )
                except OperationRefused as exc:
                    if exc.reason not in {"conflict", "busy"}:
                        raise WriteError(
                            409, "请按原批次 ID 核对结果。", "BATCH_UNVERIFIED", refused=False
                        ) from None
                    rejected = str(item.operationId)
                    break
                if result["state"] not in {"confirmed", "rejected"}:
                    break
        finally:
            await journal.recovery.finalize(target_id, batches.close, reservation, rejected)
        if connections.reader(owner, target_id) is not entry or entry.manager.epoch != body.connectionEpoch:
            raise StaleScope("环境或账户已变化，请按原操作 ID 核对结果。")
        return batches.record(owner, target_id, reservation.batch, await operation_scope(owner, target_id))

    @app.get("/api/v2/targets/{target_id}/batches/{batch_id}", response_model=BatchResult)
    async def batch_record(target_id: str, batch_id: UUID, request: Request):
        """A currently authorized device may inspect the original batch. Missing or inconsistent
        evidence, including an invalid device or an item awaiting confirmation, returns 404."""
        owner = require(request)
        return batches.record(owner, target_id, str(batch_id), await operation_scope(owner, target_id))

    @app.get("/api/v2/targets/{target_id}/operation-history", response_model=OperationHistory)
    async def operation_history(
        target_id: str,
        request: Request,
        threadId: str | None = Query(None, min_length=1, max_length=128),
        state: Literal["submitting", "awaiting_confirmation", "confirmed", "rejected", "unknown"]
        | None = None,
        cursor: str | None = Query(None, max_length=4200),
        limit: int = Query(30, ge=1, le=100),
    ):
        owner = require(request)
        return journal.history(
            owner,
            target_id,
            await operation_scope(owner, target_id),
            thread=threadId,
            state=state,
            cursor=cursor,
            limit=limit,
        )

    @app.get("/api/v2/targets/{target_id}/operations/{operation_id}", response_model=OperationView)
    async def operation(target_id: str, operation_id: UUID, request: Request):
        owner = require(request)
        return journal.record(owner, target_id, str(operation_id), await operation_scope(owner, target_id))

    @app.post("/api/v2/targets/{target_id}/operations/{operation_id}/review", response_model=OperationView)
    async def review(target_id: str, operation_id: UUID, request: Request):
        owner = require(request)
        try:
            await journal.writer.run(
                journal.review, owner, target_id, str(operation_id), await operation_scope(owner, target_id)
            )
            return journal.record(
                owner, target_id, str(operation_id), await operation_scope(owner, target_id)
            )
        except OperationRefused as exc:
            raise refusal_response(exc) from None

    @app.get("/api/v2/targets/{target_id}/operations", response_model=OperationList)
    async def operations(
        target_id: str,
        request: Request,
        threadId: str | None = Query(default=None, min_length=1, max_length=128),
    ):
        owner = require(request)
        return {"items": journal.recent(owner, target_id, threadId, await operation_scope(owner, target_id))}
