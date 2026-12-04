"""M3 internal target approval and owner claim. No network or Web route here."""

from __future__ import annotations

from time import time
from uuid import uuid4

import asyncssh

from .repository import CentralIdentity, CentralRepository
from .ssh_connector import ApprovedSSHBinding, SSHEndpoint


class TargetRegistry:
    def __init__(self, repo: CentralRepository):
        self.repo = repo

    @staticmethod
    def require_active(conn, identity: CentralIdentity, *, recent=False):
        now = time()
        row = conn.execute(
            """SELECT 1 FROM users u JOIN memberships m ON m.user_id=u.id
            JOIN devices d ON d.user_id=u.id JOIN web_sessions s ON s.device_id=d.id AND s.user_id=u.id
            WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND m.workspace_id=? AND d.id=? AND d.revoked_at IS NULL
            AND s.expires_at>? AND s.issued_at=? AND s.issued_at>=?""",
            (
                identity.user_id,
                identity.workspace_id,
                identity.device_id,
                now,
                identity.issued_at,
                now - 900 if recent else 0,
            ),
        ).fetchone()
        if not row:
            raise PermissionError("Web authorization changed")

    @staticmethod
    def binding(row) -> ApprovedSSHBinding:
        return ApprovedSSHBinding(
            row["address"], row["port"], row["linux_user"], row["socket_path"], row["host_key"]
        )

    @staticmethod
    def view(row):
        key = asyncssh.import_public_key(row["host_key"])
        return {
            "id": row["id"],
            "label": row["label"],
            "address": row["address"],
            "port": row["port"],
            "linuxUser": row["linux_user"],
            "socketPath": row["socket_path"],
            "hostFingerprint": key.get_fingerprint(),
            "targetId": row["target_id"],
        }

    @staticmethod
    def label(value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 120 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid environment label")
        return value

    def request(self, identity: CentralIdentity, label: str, endpoint: SSHEndpoint):
        label = self.label(label)
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity, recent=True)
            fields = (
                identity.workspace_id,
                identity.user_id,
                endpoint.address,
                endpoint.port,
                endpoint.username,
                endpoint.socket_path,
            )
            match = "workspace_id=? AND user_id=? AND address=? AND port=? AND linux_user=? AND socket_path=?"
            approved = conn.execute(
                f"SELECT id FROM approved_bindings WHERE enabled=1 AND {match}", fields
            ).fetchone()
            if approved:
                return {"approvalId": approved["id"], "requestId": None}
            existing = conn.execute(f"SELECT id FROM environment_requests WHERE {match}", fields).fetchone()
            if existing:
                return {"approvalId": None, "requestId": existing["id"]}
            if (
                conn.execute(
                    "SELECT COUNT(*) FROM environment_requests WHERE user_id=?", (identity.user_id,)
                ).fetchone()[0]
                >= 100
            ):
                raise ValueError("Request capacity reached")
            ident = str(uuid4())
            conn.execute(
                """INSERT INTO environment_requests
                (workspace_id,user_id,address,port,linux_user,socket_path,label,id,created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (*fields, label, ident, time()),
            )
            return {"approvalId": None, "requestId": ident}

    def requests(self, identity: CentralIdentity):
        with self.repo.db() as conn:
            self.require_active(conn, identity)
            return [
                dict(row)
                for row in conn.execute(
                    """SELECT id,label,address,port,linux_user AS linuxUser,socket_path AS socketPath
                FROM environment_requests WHERE user_id=? AND workspace_id=? ORDER BY created_at,id""",
                    (identity.user_id, identity.workspace_id),
                )
            ]

    def cancel_request(self, identity: CentralIdentity, ident: str):
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity, recent=True)
            if not conn.execute(
                "DELETE FROM environment_requests WHERE user_id=? AND workspace_id=? AND id=?",
                (identity.user_id, identity.workspace_id, ident),
            ).rowcount:
                raise KeyError("Request unavailable")

    def approve(self, user_id: str, label: str, binding: ApprovedSSHBinding) -> str:
        """Only for a trusted local provisioning workflow."""
        with self.repo.db(write=True) as conn:
            return self._approve(conn, user_id, label, binding)

    @staticmethod
    def canonical_key(binding):
        return " ".join(
            asyncssh.import_public_key(binding.host_public_key).export_public_key().decode().split()[:2]
        )

    def existing_binding(self, conn, identity, binding):
        key = self.canonical_key(binding)
        row = conn.execute(
            """SELECT * FROM approved_bindings WHERE enabled=1 AND socket_path=?
            AND ((address=? AND port=?) OR substr(host_key,1,80)=?)""",
            (binding.socket_path, binding.address, binding.port, key),
        ).fetchone()
        if row and (
            row["user_id"] != identity.user_id
            or row["workspace_id"] != identity.workspace_id
            or row["address"] != binding.address
            or row["port"] != binding.port
            or row["linux_user"] != binding.username
            or row["host_key"][:80] != key
            or row["target_id"] is not None
        ):
            raise ValueError("此环境已登记或不可用，请在环境列表核对。")
        return row

    def check_enrollment(self, identity, binding):
        with self.repo.db() as conn:
            self.require_active(conn, identity, recent=True)
            self.existing_binding(conn, identity, binding)

    def enroll_verified(self, identity, label, binding, operation, remember=None):
        """Atomically publish a verified connection in its owner's workspace."""
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity, recent=True)
            self.existing_binding(conn, identity, binding)
            approval = self._approve(conn, identity.user_id, label, binding)
            target = self._claim(conn, identity, approval)
            if remember:
                remember(conn, target)
            now = time()
            conn.execute(
                "INSERT INTO connection_attempts(target_id,operation_id,created_at,verified_at) VALUES (?,?,?,?)",
                (target, operation, now, now),
            )
            return target

    def _approve(self, conn, user_id, label, binding):
        label = self.label(label)
        key = self.canonical_key(binding)
        workspace = conn.execute(
            """SELECT w.id FROM workspaces w JOIN users u ON u.id=w.owner_id
            WHERE u.id=? AND u.enabled=1""",
            (user_id,),
        ).fetchone()
        if not workspace:
            raise KeyError("User unavailable")
        existing = conn.execute(
            """SELECT * FROM approved_bindings WHERE enabled=1 AND socket_path=?
            AND ((address=? AND port=?) OR substr(host_key,1,80)=?)""",
            (binding.socket_path, binding.address, binding.port, key),
        ).fetchone()
        if existing:
            if (
                existing["user_id"] == user_id
                and existing["address"] == binding.address
                and existing["port"] == binding.port
                and existing["linux_user"] == binding.username
                and existing["host_key"][:80] == key
            ):
                return existing["id"]
            raise ValueError("Destination already has an active binding")
        if (
            conn.execute(
                "SELECT COUNT(*) FROM approved_bindings WHERE user_id=? AND enabled=1", (user_id,)
            ).fetchone()[0]
            >= 100
        ):
            raise ValueError("Approval capacity reached")
        ident = str(uuid4())
        conn.execute(
            "INSERT INTO approved_bindings VALUES (?,?,?,?,?,?,?,?,?,1,NULL,?)",
            (
                ident,
                workspace["id"],
                user_id,
                label,
                binding.address,
                binding.port,
                binding.username,
                binding.socket_path,
                key,
                time(),
            ),
        )
        conn.execute(
            """DELETE FROM environment_requests WHERE workspace_id=? AND user_id=? AND
            address=? AND port=? AND linux_user=? AND socket_path=?""",
            (
                workspace["id"],
                user_id,
                binding.address,
                binding.port,
                binding.username,
                binding.socket_path,
            ),
        )
        return ident

    def available(self, identity: CentralIdentity):
        with self.repo.db() as conn:
            self.require_active(conn, identity)
            return [
                self.view(row)
                for row in conn.execute(
                    "SELECT * FROM approved_bindings WHERE workspace_id=? AND user_id=? AND enabled=1 ORDER BY label,id",
                    (identity.workspace_id, identity.user_id),
                )
            ]

    def claim(self, identity: CentralIdentity, approval_id: str) -> str:
        """Claim an immutable approved binding; no user-supplied endpoint fields."""
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity, recent=True)
            return self._claim(conn, identity, approval_id)

    def _claim(self, conn, identity, approval_id):
        row = conn.execute(
            "SELECT * FROM approved_bindings WHERE id=? AND workspace_id=? AND user_id=? AND enabled=1",
            (approval_id, identity.workspace_id, identity.user_id),
        ).fetchone()
        if not row:
            raise KeyError("Approval unavailable")
        if row["target_id"]:
            self.owned(conn, identity, row["target_id"])
            return row["target_id"]
        if (
            conn.execute(
                "SELECT COUNT(*) FROM target_grants WHERE workspace_id=? AND user_id=?",
                (identity.workspace_id, identity.user_id),
            ).fetchone()[0]
            >= 100
        ):
            raise ValueError("Target capacity reached")
        target = str(uuid4())
        conn.execute(
            "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES (?,?,?,'ssh','unconfigured',?)",
            (target, identity.workspace_id, row["label"], time()),
        )
        conn.execute(
            "INSERT INTO target_grants VALUES (?,?,?,'owner')",
            (identity.workspace_id, target, identity.user_id),
        )
        conn.execute("UPDATE approved_bindings SET target_id=? WHERE id=?", (target, approval_id))
        return target

    @staticmethod
    def owned(conn, identity: CentralIdentity, target_id: str):
        row = conn.execute(
            """SELECT b.* FROM approved_bindings b JOIN targets t ON t.id=b.target_id AND t.workspace_id=b.workspace_id
            JOIN target_grants g ON g.target_id=t.id AND g.workspace_id=t.workspace_id AND g.user_id=b.user_id
            WHERE t.id=? AND b.workspace_id=? AND b.user_id=? AND b.enabled=1 AND t.status!='disabled' AND g.role='owner'""",
            (target_id, identity.workspace_id, identity.user_id),
        ).fetchone()
        if not row:
            raise KeyError("Target unavailable")
        return row

    def resolve(self, identity: CentralIdentity, target_id: str) -> ApprovedSSHBinding:
        with self.repo.db() as conn:
            self.require_active(conn, identity, recent=True)
            return self.binding(self.owned(conn, identity, target_id))

    def revoke(self, approval_id: str) -> None:
        """Trusted local revocation; old approvals cannot be rebound or re-enabled."""
        with self.repo.db(write=True) as conn:
            row = conn.execute("SELECT * FROM approved_bindings WHERE id=?", (approval_id,)).fetchone()
            if not row:
                raise KeyError("Approval unavailable")
            conn.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (approval_id,))
            if row["target_id"]:
                conn.execute("UPDATE targets SET status='disabled' WHERE id=?", (row["target_id"],))
