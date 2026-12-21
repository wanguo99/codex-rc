"""Sign the exact approval shown to a device and recheck at the send lock."""

import hmac
import json
from time import time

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


def context_version(key, owner, target, scope, state, public):
    """Bind both the raw executable request and its complete display projection."""
    request_key = public["key"]
    req = state.pending.get(request_key) or state.async_pending.get(request_key)
    facts = state.facts()
    if req is None or req.submitted or facts.pending_uncertain or not facts.attached or not scope.account:
        return None
    if isinstance(req, AsyncQuestion):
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


def verify_interaction(key, owner, target, scope, manager, thread, request_key, expected):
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
    if public.get("responseDisabled"):
        raise Conflict("请先处理待审批请求并核对会话状态。")
    current = context_version(key, owner, target, scope, state, public)
    if not current or not hmac.compare_digest(expected, current):
        raise InteractionChanged("请求内容或可选操作已变化，请刷新后重新选择。")
    return req


class SharedInteractionClaims:
    def __init__(self, repo, key, owner):
        self.repo = repo
        self.key = key
        self.owner = owner

    def claim(self, target, thread, request, operation):
        with self.repo.db(write=True) as db:
            if target is not None:
                binding = db.execute(
                    """SELECT c.socket_id FROM socket_claims c JOIN approved_bindings b ON b.id=c.binding_id
                       WHERE b.target_id=? AND b.enabled=1""",
                    (target,),
                ).fetchone()
                if binding is None or binding["socket_id"] != self.owner.socket_id:
                    return
            if isinstance(request, AsyncQuestion):
                native = ["async-question", request.item_id, request.question["id"]]
            else:
                p = request.params
                if request.approval_path:
                    thread = request.approval_path[0]
                item = p.get("itemId")
                if not isinstance(item, str) or not item:
                    raise Conflict("共享环境无法识别此请求的原生项目，请在原终端核对。")
                native = [request.method, p.get("turnId"), item, p.get("approvalId")]
            # RPC and browser request IDs can differ on two clients connected to the same daemon.
            data = [
                "shared-interaction-v1",
                self.owner.user,
                self.owner.workspace,
                self.owner.socket_id,
                thread,
                *native,
            ]
            fingerprint = hmac.digest(
                self.key, json.dumps(data, separators=(",", ":")).encode(), "sha256"
            ).hex()
            if db.execute("SELECT 1 FROM native_interaction_claims LIMIT 1 OFFSET 19999").fetchone():
                raise Conflict("共享交互记录容量已满，请核对既有记录。")
            inserted = db.execute(
                """INSERT INTO native_interaction_claims(fingerprint,origin,operation_id,created_at)
                   VALUES(?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
                (fingerprint, "local" if target is None else "central", operation, time()),
            ).rowcount
            if not inserted:
                raise Conflict("此请求已有提交记录，请核对原操作。")
