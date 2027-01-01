"""Authorize, dispatch, and reconcile explicit writes to a Codex App Server."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from functools import partial
from weakref import WeakKeyDictionary

from ..attachments import image_inputs
from ..async_questions import AsyncQuestion
from ..domain import Conflict, StaleScope, ThreadFacts
from ..lifecycle import DeleteBlocked, Lifecycle
from ..plan_tool import PlanToolState, read_plan_tool, write_plan_tool
from ..rpc import RpcError
from ..usage import NativeAccountChanged
from ..workspaces import Workspaces
from .directory_tree import DirectoryTree
from .goal_attachments import GoalAttachments
from .history_channel import TargetAppServer
from .interaction_claims import InteractionChanged, verify_interaction
from .operation_journal import CONNECTION_ACCOUNT_PREFIX, OperationRefused, OperationScope
from .plan_release import PlanRelease

log = logging.getLogger(__name__)

DELETE_REFUSALS = frozenset(
    {
        "thread_writer_active",
        "thread_worker_owned",
        "thread_attached_dependency",
        "thread_fork_dependency",
        "thread_not_persisted",
    }
)


def rpc_failure(action: str, sent: bool, exc: RpcError):
    delete_block = None
    if action == "plan_release" and exc.code in {-32601, -32602}:
        return "rejected", None
    if action == "plan_tool" and (
        exc.code in {-32601, -32602} or (exc.code == -32600 and exc.reason == "config_version_conflict")
    ):
        return "rejected", None
    # Only known native pre-delete refusals prove no history was
    # deleted. Generic server errors, including unrecognized -32600,
    # may represent partially completed deletion and remain unknown.
    if sent and action == "delete" and (exc.reason in DELETE_REFUSALS or exc.code in {-32601, -32602}):
        state = "rejected"
        reason = {
            "thread_writer_active": "occupied_elsewhere",
            "thread_worker_owned": "occupied_elsewhere",
            "thread_attached_dependency": "attached_dependency",
            "thread_fork_dependency": "fork_dependency",
        }.get(exc.reason)
        if reason:
            # Native writer lock / dependency checks prove refusal but
            # cannot supply a complete count across other processes.
            delete_block = DeleteBlocked(reason).view()
        log.info(
            "Native delete refused (%s)",
            exc.reason if exc.reason in DELETE_REFUSALS else "unsupported_or_invalid_method",
        )
    else:
        state = "unknown" if sent else "rejected"
        if action == "delete" and not sent:
            delete_block = DeleteBlocked("unverifiable").view()
    return state, delete_block


@dataclass
class MessageLane:
    """One in-flight group. Never retain input or use this to replay requests."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    count: int = 0
    accepted_turn: str | None = None


class OperationExecutor:
    def __init__(self, connections, journal, key):
        self.connections = connections
        self.journal = journal
        self.key = key
        self.principals = WeakKeyDictionary()
        self.message_lanes = {}

    def input_version(self, owner, target, manager, state):
        # Bind discussion versus execution. The settings revision can advance
        # during a turn without a mode change and must not block a normal steer.
        # The epoch retires on account changes. Native account checks still run
        # independently before dispatch.
        payload = [
            "codex-rc-input-v2",
            *owner.binding,
            target,
            manager.epoch,
            state.id,
            state.collaboration.mode,
            manager.removed_at.get(state.id, 0),
            next(reversed(state.turns), None),
            state.active_turn,
            state.last_input_at,
        ]
        return hmac.digest(self.key, json.dumps(payload, separators=(",", ":")).encode(), "sha256").hex()

    def _account_scope(self, owner, target, epoch, account):
        if not account:
            return None
        accountless = isinstance(account, str)
        principal = (epoch, account) if accountless else account
        data = json.dumps(
            ["central-operations-v1", owner.workspace_id, owner.user_id, target, *principal],
            separators=(",", ":"),
        ).encode()
        stable = hmac.new(self.key, data, hashlib.sha256).hexdigest()
        return CONNECTION_ACCOUNT_PREFIX + stable if accountless else stable

    def diagnostics_current(self, owner, target, scope):
        """Other identity checks may have completed while waiting for a slower target."""
        entry = self.connections.active.get(target)
        if not entry or not scope.account or scope.epoch != entry.manager.epoch:
            return False
        latest = self._account_scope(owner, target, scope.epoch, entry.usage.latest_identity())
        return scope == self.principals.get(entry.manager) and scope.account == latest

    async def scope(self, owner, target, *, reconcile=True, report_unavailable=False):
        connections = self.connections
        try:
            entry = connections.reader(owner, target)
        except Conflict:
            if reconcile:
                await self.journal.recovery.reconcile(target)
            return OperationScope(None, None)
        if reconcile:
            await self.journal.recovery.reconcile(target)
        epoch = entry.manager.epoch
        unavailable = False
        try:
            async with asyncio.timeout(5):
                account = await entry.usage.account_identity(fresh=True, allow_accountless=True)
        except NativeAccountChanged:
            # Preserve the private missing-receipt response across a change.
            return OperationScope(None, epoch)
        except (RpcError, ConnectionError, TimeoutError):
            unavailable = True
            account = None
        except (AttributeError, TypeError, ValueError):
            account = None
        if connections.reader(owner, target) is not entry or epoch != entry.manager.epoch:
            raise StaleScope("环境或账户已变化。")
        if report_unavailable and unavailable:
            raise ConnectionError("暂时无法核对原生账号。")
        stable = self._account_scope(owner, target, epoch, account)
        current = OperationScope(stable, epoch)
        if stable:
            pinned = self.principals.get(entry.manager)
            # A connection-only scope is not a verified account. Its receipts
            # remain isolated and its in-flight guards still compare the scope.
            initial = (
                not isinstance(account, str)
                and pinned
                and (pinned.account or "").startswith(CONNECTION_ACCOUNT_PREFIX)
            )
            if pinned and pinned.epoch == epoch and pinned != current and not initial:
                # Pin a mismatch as unavailable until the runtime establishes
                # a new verified epoch, even if a previous identity returns.
                current = OperationScope(None, epoch)
                entry.manager.invalidate_account(epoch)
            self.principals[entry.manager] = current
        return current

    def _authorized_entry(self, owner, target, scope, expected_epoch, entry):
        current = self.connections.reader(owner, target)
        if (
            current.manager.epoch != scope.epoch
            or scope.epoch != expected_epoch
            or self.principals.get(current.manager) != scope
            or (entry is not None and current is not entry)
        ):
            raise StaleScope("运行环境连接已变化。")
        return current

    def _plan_tool_revision(self, owner, target, scope, entry, state: PlanToolState):
        if not state.writable:
            return None
        # A UI revision is useful only on the exact authorized device and
        # connection that requested it. Do not expose the native file version.
        fields = [
            "codex-rc:plan-tool:v1",
            *owner.binding,
            target,
            scope.epoch,
            scope.account,
            entry.rpc.codex_home,
            state.version,
            state.enabled,
            state.effective,
        ]
        data = json.dumps(fields, separators=(",", ":")).encode()
        return hmac.digest(self.key, data, "sha256").hex()

    async def plan_tool(self, owner, target, epoch):
        entry = self.connections.reader(owner, target)
        if epoch != entry.manager.epoch:
            raise StaleScope("连接已变化，请重新核对。")
        scope = await self.scope(owner, target, reconcile=False, report_unavailable=True)
        if not scope.account:
            raise Conflict("无法核对当前账号。")

        def authorize():
            self._authorized_entry(owner, target, scope, epoch, entry)

        authorize()
        state = (
            await read_plan_tool(entry.rpc, before_send=authorize)
            if isinstance(entry.rpc, TargetAppServer)
            else PlanToolState(reason="unsupported")
        )
        if await self.scope(owner, target, reconcile=False, report_unavailable=True) != scope:
            raise StaleScope("环境或账号已变化。")
        authorize()
        return {
            "targetId": target,
            "epoch": epoch,
            "enabled": state.enabled,
            "effective": state.effective,
            "writable": state.writable,
            "reason": state.reason,
            "revision": self._plan_tool_revision(owner, target, scope, entry, state),
            "pendingOperationId": self.journal.pending_plan_tool(owner, target, scope),
        }

    async def plan_release(self, owner, target, thread, epoch):
        entry = self.connections.reader(owner, target)
        if epoch != entry.manager.epoch:
            raise StaleScope("连接已变化，请重新核对。")
        entry.manager.require(thread)
        scope = await self.scope(owner, target, reconcile=False, report_unavailable=True)
        if not scope.account:
            raise Conflict("无法核对当前账号。")
        authorize = partial(self._authorized_entry, owner, target, scope, epoch, entry)
        authorize()
        check = PlanRelease(entry.manager, thread, authorize)
        state = await check.inspect(self.key, partial(self._plan_tool_revision, owner, target, scope, entry))
        if await self.scope(owner, target, reconcile=False, report_unavailable=True) != scope:
            raise StaleScope("环境或账号已变化。")
        authorize()
        pending = self.journal.pending_plan_tool(owner, target, scope, thread=thread)
        if state == "ready":
            check.ensure_current()
            if pending or self.journal.pending_plan_tool(owner, target, scope):
                state = "unavailable"
        return {
            "targetId": target,
            "threadId": thread,
            "epoch": epoch,
            "state": state,
            "enabled": check.enabled,
            "revision": check.revision if state == "ready" else None,
            "pendingOperationId": pending,
        }

    async def execute(
        self, owner, target, thread, action, body, request_key=None, *, batch=None, scope=None, launch=None
    ):
        with self.journal.execution() as executor:
            args = executor, owner, target, thread, action, body, request_key, batch, scope
            if action != "message" or not body.followCurrent:
                return await self._execute(*args, launch=launch)
            # Order arrivals before any account RPC or storage await. Different
            # devices of this owner share a lane but never share input versions.
            key = owner.workspace_id, owner.user_id, target, body.connectionEpoch, thread
            lane = self.message_lanes.setdefault(key, MessageLane())
            if lane.count >= 4:
                raise OperationRefused("busy", "此会话等待发送的消息过多，请稍后再试。")
            lane.count += 1
            try:
                entered = None
                if lane.count > 1:
                    entered = self._queued_state(owner, target, thread, body)
                try:
                    async with asyncio.timeout(10):
                        await lane.lock.acquire()
                except TimeoutError:
                    raise OperationRefused("busy", "前一条消息仍在提交，请核对后再发送。") from None
                try:
                    dispatch = body
                    if entered and lane.accepted_turn:
                        manager, state, entered_mode = entered
                        if (
                            manager.epoch == body.connectionEpoch
                            and manager.states.get(thread) is state
                            and state.collaboration.mode == entered_mode
                            and next(reversed(state.turns), None) == lane.accepted_turn
                            and state.active_turn in (lane.accepted_turn, None)
                            and state.facts().status in ("active", "idle")
                        ):
                            # Only a verified overlapping arrival may adopt the
                            # accepted predecessor. Freeze the new boundary before
                            # preflight, retaining the submitted body for dedupe.
                            dispatch = body.model_copy(
                                update={
                                    "expectedTurnId": state.active_turn,
                                    "inputVersion": self.input_version(owner, target, manager, state),
                                }
                            )
                    return await self._execute(*args, lane=lane, dispatch=dispatch)
                finally:
                    lane.lock.release()
            finally:
                lane.count -= 1
                if not lane.count:
                    del self.message_lanes[key]

    def _queued_state(self, owner, target, thread, body):
        try:
            manager = self.connections.reader(owner, target).manager
            state = manager.require(thread)
        except (Conflict, KeyError):
            return None
        if (
            manager.epoch == body.connectionEpoch
            and state.facts().attached
            and not state.facts().message_blocked
            and state.active_turn == body.expectedTurnId
            and hmac.compare_digest(body.inputVersion, self.input_version(owner, target, manager, state))
        ):
            # A queued message may adopt its predecessor's turn, never a
            # different mode that another client selected while it waited.
            return manager, state, state.collaboration.mode
        return None

    async def _execute(
        self,
        executor,
        owner,
        target,
        thread,
        action,
        body,
        request_key,
        batch,
        scope,
        *,
        lane=None,
        dispatch=None,
        launch=None,
    ):
        journal = self.journal
        entry = None
        starting = launch is not None and action == "message"
        replacing = action == "goal" and body.replaceIfIdle
        start_pending, start_checked = starting, False

        def authorize():
            nonlocal entry
            entry = self._authorized_entry(owner, target, scope, body.connectionEpoch, entry)
            if (starting or replacing) and not sent:
                key = owner.workspace_id, owner.user_id, target, body.connectionEpoch, thread
                if key in self.message_lanes:
                    raise Conflict("会话还有正在提交的消息。")
            # Resume checks the same gate in the session manager, including
            # after taking its scan lock. Release itself sets it at dispatch.
            if (
                thread
                and action not in ("plan_release", "resume")
                and entry.manager.plan_release_pending(thread)
            ):
                raise Conflict("正在等待原会话卸载，请稍后核对。")

        try:
            await journal.recovery.verify_storage()
            scope = scope or await self.scope(owner, target)
            if batch and scope != batch.scope:
                raise StaleScope("批次的连接或原生账号已变化。")
            previous = await journal.writer.run(
                journal.begin, owner, target, thread, action, body, scope, executor, request_key, batch=batch
            )
        except StaleScope:
            raise
        except Conflict as exc:
            raise OperationRefused("conflict", str(exc)) from None
        if previous:
            return journal.record(owner, target, str(body.operationId), await self.scope(owner, target))
        if dispatch is not None:
            body = dispatch
        operation = str(body.operationId)
        sent = False
        changed = None
        asynchronous = False

        def verify():
            return verify_interaction(
                self.key,
                owner,
                target,
                scope,
                entry.manager,
                thread,
                request_key,
                body.contextVersion,
                dismiss=body.dismiss,
            )

        async def check_dispatch():
            nonlocal start_pending, start_checked
            authorize()
            if start_pending:
                # Run at turn/start, after acquiring the ordinary message lock.
                # Guarded file and queue reads keep their own account checks
                # but must not recursively schedule the startup check.
                start_pending = False
                files = (
                    GoalAttachments(journal, owner, target, thread, scope, entry.rpc)
                    if launch.attachment
                    else None
                )
                await launch.verify(entry, scope, files, authorize)
                start_checked = True
            # Directory, attachment and thread verification may each involve
            # multiple awaits without an account/updated event from the daemon.
            if await self.scope(owner, target, reconcile=False) != scope:
                raise StaleScope("环境或账号已变化。")
            authorize()

        def prepare():
            if sent or asyncio.current_task().cancelling():
                raise Conflict("此操作已结束。")
            journal.ensure_executing(target, operation, executor)
            authorize()

        def before_send():
            nonlocal sent, asynchronous
            prepare()
            if launch and action == "goal":
                manager = entry.manager
                launch.arm(
                    entry, thread, scope, self.input_version(owner, target, manager, manager.require(thread))
                )
            if action == "message" and body.inputVersion is not None:
                manager = entry.manager
                if not hmac.compare_digest(
                    body.inputVersion, self.input_version(owner, target, manager, manager.require(thread))
                ):
                    raise Conflict("会话输入已变化。")
            if starting:
                if (
                    not start_checked
                    or not body.inputVersion
                    or body.followCurrent
                    or body.expectedTurnId is not None
                ):
                    raise Conflict("无法确认目标启动条件。")
                launch.check(entry, scope)
                launch.sent = True
            if action == "interaction":
                req = verify()
                asynchronous = isinstance(req, AsyncQuestion)
                if not asynchronous:
                    journal.recovery.dispatched(target, operation, executor, entry.manager, thread, req)
            sent = True

        state = "rejected"
        created_thread = None
        delete_block = None
        try:
            authorize()
            if action == "interaction":
                verify()
            async with asyncio.timeout(35):
                with entry.rpc.check_dispatch(check_dispatch):
                    result = await self._dispatch(
                        owner,
                        target,
                        entry,
                        thread,
                        action,
                        body,
                        operation,
                        request_key,
                        authorize,
                        before_send,
                        scope,
                        prepare,
                        launch,
                    )
                authorize()
                if action == "message":
                    if lane is not None:
                        lane.accepted_turn = result
                else:
                    created_thread = result
                state = (
                    "awaiting_confirmation" if action == "interaction" and not asynchronous else "confirmed"
                )
        except InteractionChanged as exc:
            state = "unknown" if sent else "rejected"
            changed = str(exc)
        except asyncio.CancelledError:
            state = "unknown" if sent else "rejected"
            raise
        except DeleteBlocked as exc:
            state = "unknown" if sent else "rejected"
            if action == "delete" and not sent:
                delete_block = exc.view()
        except RpcError as exc:
            state, delete_block = rpc_failure(action, sent, exc)
        except (Conflict, KeyError, PermissionError, ConnectionError, TimeoutError):
            state = "unknown" if sent else "rejected"
            if action == "delete" and not sent:
                delete_block = DeleteBlocked("unverifiable").view()
        except Exception:
            # A malformed or lost response after transmission has unknown outcome.
            state = "unknown" if sent else "rejected"
        finally:
            evidence = journal.recovery.evidence.get((target, operation))
            if evidence and evidence.executor == executor:
                state = evidence.outcome
            await journal.recovery.finalize(
                target, journal.finish, target, operation, executor, state, created_thread
            )
            if state == "rejected" and delete_block:
                journal.remember_block(target, operation, delete_block)
        receipt = journal.record(owner, target, operation, await self.scope(owner, target))
        if changed and receipt["state"] == "rejected":
            raise OperationRefused("interaction", changed)
        return receipt

    async def _dispatch(
        self,
        owner,
        target,
        entry,
        thread,
        action,
        body,
        operation,
        request_key,
        authorize,
        before_send,
        scope,
        prepare,
        launch,
    ):
        manager = entry.manager
        if action == "plan_release":
            check = PlanRelease(manager, thread, authorize)
            state = await check.inspect(
                self.key, partial(self._plan_tool_revision, owner, target, scope, entry)
            )
            if state != "ready":
                raise Conflict("当前会话暂时不能停止订阅。")
            await check.release(body.expectedRevision, before_send)
            if await self.scope(owner, target, reconcile=False) != scope:
                raise StaleScope("环境或账号已变化。")
            return None
        if action == "plan_tool":
            if not isinstance(entry.rpc, TargetAppServer):
                raise Conflict("需要独立的配置读取连接。")

            def matches(state):
                expected = self._plan_tool_revision(owner, target, scope, entry, state)
                return expected is not None and hmac.compare_digest(expected, body.expectedRevision)

            await write_plan_tool(
                entry.rpc, body.enabled, matches, before_send=before_send, before_read=authorize
            )
            # Both clients may agree on a different account after dispatch,
            # even if neither received an account/updated event. The outer
            # authorize() then rechecks the owner before confirming the receipt.
            if await self.scope(owner, target, reconcile=False) != scope:
                raise StaleScope("环境或账号已变化。")
            return None
        if action == "resume":
            await manager.resume_saved(thread, before_send=before_send)
            return None
        if action == "create":
            verify = None
            if body.directoryToken is not None:
                tree = DirectoryTree(self.key, owner, target, entry)
                verify = partial(tree.verify, token=body.directoryToken)
            return await Workspaces(manager).start_remote(
                body.cwd,
                before_send=before_send,
                authorize=authorize,
                windows=entry.windows,
                verify_directory=verify,
            )
        if action in {"rename", "archive", "unarchive", "delete"}:
            await Lifecycle(manager).change(
                thread,
                action,
                archived=action == "unarchive" or getattr(body, "archived", False),
                name=getattr(body, "name", None),
                saved_side_chat_ids=tuple(getattr(body, "savedSideChatIds", ())),
                before_send=before_send,
            )
            return None

        # Verify this current-account thread before a write. A just-created,
        # unmaterialized thread can be verified via native read instead.
        await Lifecycle(manager).find(thread, False)
        authorize()
        if action == "message":
            return await self._message(entry, thread, body, operation, authorize, before_send)
        elif action == "goal":
            result = await Workspaces(manager).change_goal(
                thread,
                body.change,
                body.expectedUpdatedAt,
                body.objective,
                expected_revision=body.expectedRevision,
                expected_mode_revision=body.expectedModeRevision,
                expected_proposal_revision=body.expectedProposalRevision,
                expected_switch_revision=body.expectedSwitchRevision,
                attachments=GoalAttachments(self.journal, owner, target, thread, scope, entry.rpc),
                attachment_operation=operation if body.useAttachment else None,
                before_file=prepare,
                before_send=before_send,
                creation_mode=body.creationMode,
                replace_if_idle=body.replaceIfIdle,
            )
            if launch:
                launch.goal = result
        elif action == "settings" and body.collaborationMode:
            await entry.usage.switch_mode(
                thread,
                body.collaborationMode,
                body.expectedModeRevision,
                expected_proposal_revision=body.expectedProposalRevision,
                before_send=before_send,
            )
        elif action == "settings":
            await entry.usage.change(thread, body.intent()["settings"], before_send=before_send)
        elif action == "permissions":
            await entry.usage.change_profile(thread, body.permissions, before_send=before_send)
        elif action == "interrupt":
            latest = (await entry.rpc.call("thread/read", {"threadId": thread, "includeTurns": False}))[
                "thread"
            ]
            authorize()
            if latest.get("id") != thread or ThreadFacts.observe(latest).status != "active":
                raise Conflict("任务已变化。")
            await manager.interrupt(thread, body.expectedTurnId, before_send=before_send)
        elif action == "interaction" and body.dismiss:
            # Serialize with replies. There is no native request to resolve:
            # the final version and owner check guards the RC store update.
            state = manager.require(thread)
            async with state.lock:
                if await self.scope(owner, target, reconcile=False) != scope:
                    raise StaleScope("环境或账号已变化。")
                authorize()
                req = state.async_pending.get(request_key)
                if req is None or manager.require(thread) is not state:
                    raise Conflict("此问题已处理或已过期。")
                await self.connections.thread_store.dismiss(entry, state, req, before_send)
        elif action == "interaction":
            await manager.answer(
                thread, request_key, body.choice, body.answers, operation, before_send=before_send
            )
        else:
            raise Conflict("不支持此操作。")
        return None

    async def _message(self, entry, thread, body, operation, authorize, before_send):
        manager = entry.manager
        files = [{"type": "text", "text": f"文件附件 {file.name}\n{file.content}"} for file in body.files]
        images = []
        model = None
        if body.images:
            catalog = await entry.usage.models(thread)
            state_now = manager.require(thread)
            model = state_now.summary().get("model")
            available = next((item for item in catalog["items"] if item["model"] == model), None)
            if not available or "image" not in (available.get("inputModalities") or []):
                raise Conflict("当前模型图片输入能力不可用。")
            images = await asyncio.to_thread(image_inputs, body.images)
            authorize()

        def claim():
            current = manager.require(thread)
            facts = current.facts()
            if not facts.attached or facts.message_blocked or facts.active_turn != body.expectedTurnId:
                raise Conflict("会话或待交互状态已变化。")
            if images and current.summary().get("model") != model:
                raise Conflict("模型已变化，请重新核对图片输入能力。")
            before_send()

        result = await manager.send_message(
            thread,
            body.text,
            body.expectedTurnId,
            operation,
            images=images,
            files=files,
            before_send=claim,
        )
        return result["turnId"]
