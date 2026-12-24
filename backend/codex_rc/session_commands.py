"""Explicit native writes using the owning manager’s current state and locks."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING
from uuid import uuid4

from .async_questions import AsyncQuestion
from .domain import (
    Conflict,
    ThreadFacts,
    ThreadState,
    UncertainOperation,
)
from .rpc import AppServer, RpcError
from .session_scan import read_thread

if TYPE_CHECKING:
    from .sessions import SessionManager


async def send_message(
    manager: SessionManager,
    ident: str,
    text: str,
    expected: str | None,
    operation_id: str | None = None,
    images: list[dict] | None = None,
    *,
    files: list[dict] | None = None,
    before_send: Callable[[], None] | None = None,
) -> dict:
    s = manager.require(ident)
    async with s.lock:
        rpc = manager.ensure_connected()
        facts = s.facts()
        if facts.message_blocked or not facts.attached:
            raise Conflict("请先处理待交互请求。")
        epoch = manager.epoch
        # Codex accepts a new turn after systemError. Keep the same input
        # boundary even if another device finishes a turn during preflight.
        recovering = facts.status == "systemError"
        boundary = next(reversed(s.turns), None)
        if recovering and boundary:
            if expected is not None or facts.active_turn:
                raise Conflict("会话状态已变化。")
            page = await rpc.call(
                "thread/turns/list",
                {
                    "threadId": ident,
                    "limit": 1,
                    "itemsView": "notLoaded",
                    "sortDirection": "desc",
                },
            )
            latest = page.get("data") or []
            if len(latest) != 1 or latest[0].get("id") != boundary or latest[0].get("status") == "inProgress":
                raise Conflict("上一轮已变化。")
        meta = read_thread(await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}), ident)
        facts = s.facts()
        if epoch != manager.epoch or manager.states.get(ident) is not s or facts.message_blocked:
            raise Conflict("会话状态已变化。")
        native = ThreadFacts.observe(meta)
        if meta.get("id") != ident or not manager.eligible(meta) or not native.can_accept_direct_input:
            raise Conflict("当前会话不接受直接输入。")
        if native.flags and not (native.status == "active" and expected and native.steer_flags_known):
            raise Conflict("请先处理待交互请求。")

        def claim():
            facts = s.facts()
            if (
                manager.epoch != epoch
                or manager.rpc is not rpc
                or manager.states.get(ident) is not s
                or not manager.allowed(ident)
                or not facts.attached
                or facts.message_blocked
                or facts.active_turn != expected
                or (recovering and next(reversed(s.turns), None) != boundary)
            ):
                raise Conflict("会话状态已变化。")
            if before_send:
                before_send()

        guard = {"before_send": claim} if isinstance(rpc, AppServer) or before_send else {}
        inputs = [{"type": "text", "text": text}] if text else []
        inputs.extend(files or [])
        inputs.extend(images or [])
        if native.status in ("idle", "systemError") and expected is None:
            result = await rpc.call(
                "turn/start",
                {
                    "threadId": ident,
                    "input": inputs,
                    "clientUserMessageId": operation_id or str(uuid4()),
                },
                **guard,
            )
            s.absorb_turn(result["turn"])
            s.metadata["status"] = (
                {"type": "active", "activeFlags": []}
                if result["turn"].get("status") == "inProgress"
                else s.metadata.get("status")
            )
        elif native.status == "active" and expected is not None and facts.active_turn == expected:
            result = await rpc.call(
                "turn/steer",
                {
                    "threadId": ident,
                    "expectedTurnId": expected,
                    "input": inputs,
                    "clientUserMessageId": operation_id or str(uuid4()),
                },
                **guard,
            )
        else:
            raise Conflict("会话状态已变化，请刷新后再发送。")
        manager.changed()
        return {"accepted": True}


async def interrupt(
    manager: SessionManager, ident: str, expected: str, *, before_send: Callable[[], None] | None = None
) -> None:
    s = manager.require(ident)
    async with s.lock:
        rpc = manager.ensure_connected()
        epoch = manager.epoch

        def check():
            facts = s.facts()
            if (
                manager.epoch != epoch
                or manager.rpc is not rpc
                or manager.states.get(ident) is not s
                or not manager.allowed(ident)
                or not facts.attached
                or facts.pending_uncertain
                or facts.active_turn != expected
            ):
                raise Conflict("当前任务已变化。")

        def claim():
            check()
            if before_send:
                before_send()

        check()
        await rpc.call(
            "turn/interrupt",
            {"threadId": ident, "turnId": expected},
            **({"before_send": claim} if isinstance(rpc, AppServer) or before_send else {}),
        )


async def _answer_async_question(
    manager: SessionManager,
    s: ThreadState,
    req: AsyncQuestion,
    choice: str | None,
    answers: dict[str, list[str]] | None,
    operation_id: str | None,
    *,
    before_send: Callable[[], None] | None,
) -> None:
    # Caller holds the thread lock. This is normal user input, not an
    # App Server request response. Read and recheck the existing target.
    rpc = manager.ensure_connected()
    epoch = manager.epoch
    ident = s.id
    if choice is not None or req.submitted:
        raise Conflict("请选择或输入有效的提问答案。")
    try:
        text = req.reply_text(answers)
    except ValueError as exc:
        raise Conflict(str(exc)) from None
    question_id = req.question["id"]
    expected = s.active_turn

    def check():
        facts = s.facts()
        if (
            manager.epoch != epoch
            or manager.rpc is not rpc
            or manager.states.get(ident) is not s
            or s.async_pending.get(req.key) is not req
            or req.submitted
            or req.question["id"] != question_id
            or facts.blocking_attention
            or not facts.attached
            or facts.active_turn != expected
        ):
            raise Conflict("问题或会话状态已变化，请核对后重试。")

    check()
    meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}))["thread"]
    check()
    native = ThreadFacts.observe(meta)
    if (
        meta.get("id") != ident
        or not manager.eligible(meta)
        or not native.can_accept_direct_input
        or native.flags
    ):
        raise Conflict("会话暂不接受直接输入，请先处理阻塞交互。")
    params = {
        "threadId": ident,
        "input": [{"type": "text", "text": text}],
        "clientUserMessageId": operation_id or str(uuid4()),
    }
    if native.status == "idle" and expected is None:
        method = "turn/start"
    elif native.status == "active" and expected:
        method = "turn/steer"
        params["expectedTurnId"] = expected
    else:
        raise Conflict("会话状态已变化，请刷新后回答。")
    claimed = False

    def claim():
        nonlocal claimed
        check()
        if before_send:
            before_send()
        if manager.claim_interaction:
            manager.claim_interaction(ident, req, operation_id)
        req.submitted = True
        req.operation_id = operation_id
        claimed = True
        manager.changed()

    try:
        result = await rpc.call(method, params, before_send=claim)
    except RpcError:
        # A definitive upstream rejection may be corrected manually.
        if s.async_pending.get(req.key) is req:
            req.submitted = False
            req.operation_id = None
            manager.changed()
        raise
    except Exception:
        if claimed:
            raise UncertainOperation("答案送达状态未知，请在原终端核对。") from None
        raise
    # Admission of ordinary input is confirmation (the agent can continue
    # independently), and the native reply is also replayed by other clients.
    if (
        manager.epoch != epoch
        or manager.rpc is not rpc
        or manager.states.get(ident) is not s
        or (s.async_pending.get(req.key) is not req and question_id not in s.answered_questions)
    ):
        raise UncertainOperation("问题或会话已变化，请核对答案送达状态。")
    s.answered_questions[question_id] = None
    s.async_pending.pop(req.key, None)
    if method == "turn/start" and manager.states.get(ident) is s and manager.epoch == epoch:
        s.absorb_turn(result["turn"])
        if result["turn"].get("status") == "inProgress":
            s.metadata["status"] = {"type": "active", "activeFlags": []}
    if operation_id:
        manager.on_resolved(operation_id)
    manager.changed()


async def answer(
    manager: SessionManager,
    ident: str,
    key: str,
    choice: str | None,
    answers: dict[str, list[str]] | None,
    operation_id: str | None = None,
    *,
    before_send: Callable[[], None] | None = None,
) -> None:
    s = manager.require(ident)
    async with s.lock:
        rpc = manager.ensure_connected()
        req = s.pending.get(key)
        if req is None:
            async_request = s.async_pending.get(key)
            if async_request is None:
                raise Conflict("该请求已处理或已过期。")
            await _answer_async_question(
                manager,
                s,
                async_request,
                choice,
                answers,
                operation_id,
                before_send=before_send,
            )
            return
        if manager.states.get(ident) is not s or s.facts().pending_uncertain or not s.attached:
            raise Conflict("会话正在重新同步，请稍后核对。")
        public = next(x for x in s.public_pending() if x["key"] == key)
        if choice is not None and choice not in public["options"]:
            raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
        payload = req.response(choice, answers)
        epoch = manager.epoch
        committed = False
        if req.approval_path:
            await manager.child_approvals.verify_dispatch(manager, req.approval_path)

        def claim():
            nonlocal committed
            # A terminal client may resolve the request while this client
            # waits for the transport's send lock. Recheck at that boundary.
            if (
                manager.epoch != epoch
                or manager.rpc is not rpc
                or manager.states.get(ident) is not s
                or not manager.allowed(ident)
                or s.pending.get(key) is not req
                or (req.approval_path and not manager.child_approvals.current(manager, req.approval_path))
                or req.submitted
                or s.facts().pending_uncertain
                or not s.attached
            ):
                raise Conflict("该请求已处理或会话正在重新同步。")
            if (
                choice is not None
                and choice not in next(item for item in s.public_pending() if item["key"] == key)["options"]
            ):
                raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
            if before_send:
                before_send()
            if manager.claim_interaction:
                manager.claim_interaction(ident, req, operation_id)
            req.operation_id = operation_id
            req.submitted = True
            committed = True
            manager.changed()

        try:
            await rpc.respond(req.request_id, payload, before_send=claim)
        except Exception:
            if not committed:
                raise
            # Never automatically retry a potentially delivered decision.
            raise UncertainOperation("响应发送状态未知，请等待重新连接或在终端核对。")
