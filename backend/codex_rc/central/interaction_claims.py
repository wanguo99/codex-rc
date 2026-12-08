"""One durable send reservation for the two views of a verified Local socket."""

import hmac
import json
from time import time

from ..async_questions import AsyncQuestion
from ..domain import Conflict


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
                native = ["async-question", request.item_id]
            else:
                p = request.params
                item = p.get("itemId")
                if not isinstance(item, str) or not item:
                    raise Conflict("共享后台无法识别此请求的原生项目，请在原终端核对。")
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
