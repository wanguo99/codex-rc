"""Sign the exact approval shown to a device and recheck at the send lock."""

import hmac
import json

from ..async_questions import AsyncQuestion
from ..domain import APPROVALS, MCP_ELICITATION, PERMISSION, QUESTION, Conflict


class InteractionChanged(Conflict):
    pass


def _answerable(questions):
    if not isinstance(questions, list) or not 1 <= len(questions) <= 32:
        return False
    ids = set()
    for question in questions:
        if not isinstance(question, dict):
            return False
        ident = question.get("id")
        text = question.get("question")
        options = question.get("options")
        if (
            not isinstance(ident, str)
            or not 1 <= len(ident) <= 128
            or ident in ids
            or not isinstance(text, str)
            or not text.strip()
            or (
                options is not None
                and (
                    not isinstance(options, list)
                    or not all(
                        isinstance(option, dict)
                        and isinstance(option.get("label"), str)
                        and option["label"].strip()
                        for option in options
                    )
                )
            )
        ):
            return False
        ids.add(ident)
    return True


def context_version(key, owner, target, scope, state, public, *, dismiss=False):
    """Bind both the raw executable request and its complete display projection."""
    request_key = public["key"]
    req = state.pending.get(request_key) or state.async_pending.get(request_key)
    facts = state.facts()
    if req is None or req.submitted or facts.pending_uncertain or not facts.attached or not scope.account:
        return None
    if dismiss:
        # A local dismissal is a separate user decision. Neither an approval
        # nor a queued answer can be redeemed with this version, or vice versa.
        if not isinstance(req, AsyncQuestion):
            return None
        public = {k: v for k, v in public.items() if k != "responseDisabled"}
        native = ["dismiss-async", req.item_id, req.question]
    elif isinstance(req, AsyncQuestion):
        if not _answerable([req.question]):
            return None
        if public.get("responseDisabled"):
            if (
                not any(p.method in APPROVALS | {PERMISSION} for p in state.pending.values())
                or not facts.can_accept_direct_input
                or not facts.input_turn_known
                or any(flag != "waitingOnApproval" for flag in facts.flags)
            ):
                return None
        # Availability may change after an approval on the same active turn.
        # The queued answer remains bound to its full prompt and turn. Actual
        # dispatch always requires direct input to be available again.
        public = {k: v for k, v in public.items() if k != "responseDisabled"}
        native = ["async", req.item_id, req.question]
    else:
        if (
            public.get("responseDisabled")
            or type(req.request_id) not in (str, int)
            or not req.belongs_to(state.id)
            or req.method not in APPROVALS | {QUESTION, PERMISSION, MCP_ELICITATION}
            or (req.method == MCP_ELICITATION and not public.get("options"))
        ):
            return None
        if req.method == QUESTION and not _answerable(req.params.get("questions")):
            return None
        if req.method == PERMISSION and (
            not isinstance(req.params.get("permissions"), dict)
            or (req.params.get("cwd") or "") != public.get("cwd")
            or (req.params.get("reason") or "") != public.get("reason")
        ):
            return None
        if req.method in APPROVALS and (
            not public.get("options")
            or public.get("contextIssue") in {"unsupported", "oversize"}
            or (req.method == "item/fileChange/requestApproval" and public.get("contextIncomplete"))
        ):
            return None
        native = [req.request_id, req.method, req.params, req.item_context]
        if req.approval_path:
            native.append(req.approval_path)
    payload = [
        "central-interaction-v1",
        *owner.binding,
        target,
        scope.account,
        scope.epoch,
        state.id,
        state.active_turn,
        request_key,
        native,
        public,
    ]
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (TypeError, ValueError, RecursionError):
        return None
    return hmac.digest(key, encoded, "sha256").hex()


def verify_interaction(key, owner, target, scope, manager, thread, request_key, expected, *, dismiss=False):
    state = manager.require(thread)
    if thread not in manager.verified or scope.epoch != manager.epoch:
        raise Conflict("会话归属尚未核验。")
    req = state.pending.get(request_key) or state.async_pending.get(request_key)
    if req is None or req.submitted:
        raise Conflict("此请求已提交或已撤回。")
    if (
        not isinstance(req, AsyncQuestion)
        and req.approval_path
        and not manager.child_approvals.current(manager, req.approval_path)
    ):
        raise Conflict("子代理会话归属已变化。")
    public = (
        req.public(not state.facts().direct_input_ready) if isinstance(req, AsyncQuestion) else req.public()
    )
    if public.get("responseDisabled") and not dismiss:
        raise Conflict("请先处理待审批请求并核对会话状态。")
    current = context_version(key, owner, target, scope, state, public, dismiss=dismiss)
    if not current or not hmac.compare_digest(expected, current):
        raise InteractionChanged("请求内容或可选操作已变化，请刷新后重新选择。")
    return req
