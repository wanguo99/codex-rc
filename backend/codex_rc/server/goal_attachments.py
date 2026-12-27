"""Authorize native objective files with the existing owner-scoped operation journal."""

from __future__ import annotations

import hmac
import json
from uuid import UUID

from ..goal_files import (
    GoalFileError,
    is_reference,
    parse_reference,
    read_goal_file,
    supports_attachments,
    write_goal_file,
)
from ..workspaces import GoalChanged, Workspaces


def file_fingerprint(key: bytes, request_digest: str, objective: str) -> str:
    # The original request digest includes the operation ID and all intent fields.
    # A separate tag verifies a later read without storing the text or the path.
    data = b"goal-text-v1\0" + request_digest.encode("ascii") + b"\0" + objective.encode()
    return f"g1:{request_digest}:{hmac.digest(key, data, 'sha256').hex()}"


class GoalAttachments:
    def __init__(self, journal, owner, target, thread, scope, rpc):
        self.journal = journal
        self.owner = owner
        self.target = target
        self.thread = thread
        self.scope = scope
        self.rpc = rpc

    def _receipt(self, *, operation=None, directory=None):
        if not self.scope.account or not supports_attachments(self.rpc):
            raise GoalFileError
        # Never use a client-supplied operation ID as a directory. Only a key
        # derived from this binding and this operation can authorize a read.
        journal, owner = self.journal, self.owner
        with journal.repo.db() as db:
            journal.registry.require_active(db, owner)
            binding = journal.registry.owned(db, owner, self.target)
            rows = db.execute(
                """SELECT operation_id, fingerprint FROM central_operations
                   WHERE workspace_id=? AND user_id=? AND target_id=? AND thread_id=?
                     AND account_scope=? AND action='goal' AND fingerprint GLOB 'g1:*'
                     AND state=? AND (? IS NULL OR operation_id=?)""",
                (
                    owner.workspace_id,
                    owner.user_id,
                    self.target,
                    self.thread,
                    self.scope.account,
                    "submitting" if operation is not None else "confirmed",
                    operation,
                    operation,
                ),
            )
            for row in rows:
                fields = [
                    "goal-directory-v1",
                    owner.workspace_id,
                    owner.user_id,
                    self.target,
                    binding["id"],
                    self.scope.account,
                    self.thread,
                    self.rpc.codex_home,
                    row["operation_id"],
                    row["fingerprint"],
                ]
                data = json.dumps(fields, separators=(",", ":")).encode()
                key = str(UUID(bytes=hmac.digest(journal.key, data, "sha256")[:16], version=4))
                if operation is not None or key == directory:
                    return key, row["fingerprint"]
        raise GoalFileError

    def _verify(self, fingerprint, text):
        digest = fingerprint.split(":")[1]
        if not hmac.compare_digest(fingerprint, file_fingerprint(self.journal.key, digest, text)):
            raise GoalFileError

    async def save(self, operation, text, *, before_send):
        key, fingerprint = self._receipt(operation=operation)
        self._verify(fingerprint, text)
        return await write_goal_file(self.rpc, key, text, before_send=before_send)

    async def read(self, reference, *, before_send):
        directory = parse_reference(self.rpc, reference)
        if directory is None:
            raise GoalFileError
        key, fingerprint = self._receipt(directory=directory)
        text = await read_goal_file(self.rpc, key, before_send=before_send)
        self._verify(fingerprint, text)
        return text


async def present_goal(executor, owner, target, entry, scope, response):
    """Only an explicit Goal detail read may expand a verified native reference."""
    rpc, manager, state = entry.rpc, entry.manager, scope.state
    response["attachmentSupported"] = supports_attachments(rpc)
    goal = response["goal"]
    if not goal or not is_reference(goal["objective"]):
        return response
    reference = goal["objective"]
    response["goal"] = {**goal, "objective": "", "attachment": "unavailable"}
    observed = state.goal_seq

    def check():
        manager.validate_read(scope)
        if (
            executor.connections.reader(owner, target) is not entry
            or manager.rpc is not rpc
            or state.goal_seq != observed
            or not state.attached
        ):
            raise GoalChanged("任务目标已变化，请刷新核对。")

    if parse_reference(rpc, reference) is None:
        return response
    account = await executor.scope(owner, target, reconcile=False)
    check()
    files = GoalAttachments(executor.journal, owner, target, state.id, account, rpc)
    try:
        text = await files.read(reference, before_send=check)
    except GoalFileError:
        check()
        return response
    check()
    verified = await Workspaces(manager).verify_goal(state.id, goal)
    current = await executor.scope(owner, target, reconcile=False)
    check()
    if current == account:
        response["goal"] = {**verified, "objective": text, "attachment": "file"}
    return response
