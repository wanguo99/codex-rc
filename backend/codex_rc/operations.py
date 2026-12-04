"""Persist only operation identity/state, never payloads or approval answers."""

from __future__ import annotations

import json
from time import time
from uuid import uuid4

from fastapi import HTTPException

from .auth import Auth, Identity


class Operations:
    def __init__(self, auth: Auth):
        self.auth = auth

    def begin(
        self, identity: Identity, operation_id: str | None, action: str, body: dict
    ) -> tuple[str, str | None]:
        ident = operation_id or str(uuid4())
        fingerprint = self.auth.digest(
            json.dumps([action, body], ensure_ascii=False, sort_keys=True, separators=(",", ":")), "operation"
        )
        with self.auth.db() as conn:
            row = conn.execute(
                "SELECT device,fingerprint,state FROM operations WHERE id=?", (ident,)
            ).fetchone()
            if row:
                if row[:2] != (identity.device_id, fingerprint):
                    raise HTTPException(409, "操作标识已被使用。")
                return ident, row[2]
            # Only terminal entries are eligible for retention cleanup; uncertain records never replay.
            conn.execute(
                "DELETE FROM operations WHERE updated<? AND state IN ('confirmed','rejected')",
                (time() - 30 * 86400,),
            )
            if conn.execute("SELECT COUNT(*) FROM operations").fetchone()[0] >= 20000:
                raise HTTPException(503, "操作记录容量已满，请管理员核对。")
            conn.execute(
                "INSERT INTO operations(id,device,fingerprint,state,updated,action) VALUES (?,?,?,?,?,?)",
                (ident, identity.device_id, fingerprint, "submitting", time(), action.split(":", 1)[0]),
            )
        return ident, None

    def update(self, ident: str, state: str, resource_id: str | None = None) -> None:
        with self.auth.db() as conn:
            conn.execute(
                "UPDATE operations SET state=?,updated=?,resource_id=COALESCE(?,resource_id) WHERE id=? AND state='submitting'",
                (state, time(), resource_id, ident),
            )

    def confirmed_interaction(self, ident):
        with self.auth.db() as conn:
            conn.execute(
                """UPDATE operations SET state='confirmed',updated=? WHERE id=? AND action='answer'
                         AND state IN ('submitting','awaiting_confirmation','unknown')""",
                (time(), ident),
            )

    def get(self, identity: Identity, ident: str) -> dict:
        with self.auth.db() as conn:
            row = conn.execute(
                "SELECT state,updated,device,resource_id FROM operations WHERE id=?", (ident,)
            ).fetchone()
        if row is None or row[2] != identity.device_id:
            raise HTTPException(404, "操作不可用。")
        return {"operationId": ident, "state": row[0], "updatedAt": row[1], "resourceId": row[3]}

    def disconnected(self) -> None:
        with self.auth.db() as conn:
            conn.execute(
                "UPDATE operations SET state='unknown',updated=? WHERE state IN ('submitting','awaiting_confirmation')",
                (time(),),
            )
