"""M3 internal target approval and owner claim. No network or Web route here."""

from __future__ import annotations

import os
import pwd
import stat
from dataclasses import replace
from pathlib import Path
from time import time
from uuid import uuid4

import asyncssh

from ..domain import Conflict
from .trusted_hosts import canonical_host_key
from .ownership import active_inventory, has_policy
from .local_target import active_bindings

from .repository import CentralIdentity, CentralRepository
from .ssh_connector import ApprovedSSHBinding, SSHEndpoint, WINDOWS_DEFAULT_SOCKET


class TargetRegistry:
    def __init__(
        self,
        repo: CentralRepository,
        local=None,
        *,
        direct_hosts=None,
        windows_hosts=None,
        local_guard=None,
        self_ssh=None,
    ):
        self.repo = repo
        self.local = local
        if self_ssh and (local is not None or direct_hosts is None):
            raise ValueError("Self SSH cannot coexist with Local or unpinned SSH.")
        if self_ssh and direct_hosts.get(self_ssh.endpoint) not in direct_hosts.loopback_keys:
            raise ValueError("Self SSH must pin the deployment host's SSH identity.")
        self.self_ssh = self_ssh
        self.direct_hosts = direct_hosts
        self.local_guard = local_guard or direct_hosts
        self.windows_hosts = {
            endpoint: canonical_host_key(key) for endpoint, key in (windows_hosts or {}).items()
        }
        self.windows_keys = frozenset(self.windows_hosts.values())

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
            "sshPlatform": "windows" if row["socket_path"] == WINDOWS_DEFAULT_SOCKET else "linux",
            "hostFingerprint": key.get_fingerprint(),
            "targetId": row["target_id"],
        }

    def permits_self_ssh(self, conn, binding, user, workspace):
        grant = self.self_ssh
        if (
            not grant
            or user != grant.owner
            or (binding.address, binding.port) != grant.endpoint
            or self.canonical_key(binding) not in self.direct_hosts.loopback_keys
            or not conn.execute(
                """SELECT 1 FROM users u JOIN memberships m ON m.user_id=u.id
                   WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND m.workspace_id=?""",
                (user, workspace),
            ).fetchone()
        ):
            return False
        try:
            if (
                binding.username != pwd.getpwuid(os.geteuid()).pw_name
                or pwd.getpwnam(binding.username).pw_uid != os.geteuid()
            ):
                return False
            path = Path(binding.socket_path)
            # The exact configured alias may be the native CLI's stable symlink.
            # Its canonical target is fixed at deployment startup and must
            # remain an owned, non-writable-by-others Unix socket.
            if (
                path != grant.socket
                or path.resolve(strict=True) != grant.canonical_socket
                or path.lstat().st_uid != os.geteuid()
            ):
                return False
            for parent in {path.parent.resolve(strict=True), grant.canonical_socket.parent}:
                directory = parent.stat()
                if (
                    not stat.S_ISDIR(directory.st_mode)
                    or directory.st_uid != os.geteuid()
                    or directory.st_mode & 0o022
                ):
                    return False
            info = grant.canonical_socket.lstat()
            return stat.S_ISSOCK(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022
        except (KeyError, OSError, RuntimeError):
            return False

    def transport_binding(self, binding):
        # Only called after policy_socket has verified the owner, pin and exact
        # configured alias. Never let an alias redirect the live transport.
        grant = self.self_ssh
        if (
            grant
            and (binding.address, binding.port) == grant.endpoint
            and Path(binding.socket_path) == grant.socket
            and not self.direct_hosts.allows_account(binding)
        ):
            return replace(binding, socket_path=str(grant.canonical_socket))
        return binding

    def policy_socket(self, conn, binding, user, workspace):
        endpoint = binding.address, binding.port
        key = self.canonical_key(binding)
        if binding.windows:
            if (
                self.windows_hosts.get(endpoint) != key
                or self.local_guard is None
                or self.local_guard.is_local(binding)
                or has_policy(conn)
            ):
                raise Conflict("此 Windows 环境不在可信 SSH 范围内，或当前部署启用了独立 Socket 归属策略。")
            return None
        if endpoint in self.windows_hosts or key in self.windows_keys:
            raise Conflict("此主机已配置为 Windows 原生环境。")
        if self.direct_hosts is not None:
            if self.direct_hosts.get(endpoint) != key:
                raise ValueError("The SSH endpoint is outside the trusted direct-enrollment boundary.")
            allowed = (
                self.local.permits_ssh(binding) if self.local else self.direct_hosts.allows_account(binding)
            )
            if not allowed and not self.permits_self_ssh(conn, binding, user, workspace):
                raise Conflict("服务账号的 Codex 仅向获得本机权限或明确同账号 SSH 授权的用户开放。")
        inventory = active_inventory(conn)
        if not inventory:
            if self.direct_hosts is not None:
                return None
            if active_bindings(conn):
                raise ValueError("An active Local target requires verified SSH ownership.")
            return None
        status, _, owner = inventory.assess(binding, user, workspace)
        if status != "confirmed":
            raise ValueError("Socket ownership has not been verified for this workspace.")
        if inventory.local == owner and active_bindings(conn):
            raise ValueError("This Socket is already registered as the Local target.")
        return owner.socket_id

    @staticmethod
    def canonical_claim(conn, socket_id):
        if socket_id:
            return conn.execute(
                """SELECT b.* FROM socket_claims c JOIN approved_bindings b ON c.binding_id=b.id
                   WHERE c.socket_id=? AND b.enabled=1""",
                (socket_id,),
            ).fetchone()

    @staticmethod
    def verified_claim(conn, binding_id):
        return (
            not has_policy(conn)
            or conn.execute("SELECT 1 FROM socket_claims WHERE binding_id=?", (binding_id,)).fetchone()
            is not None
        )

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
            inventory = active_inventory(conn)
            if (
                inventory
                and inventory.assess(endpoint, identity.user_id, identity.workspace_id)[0] == "conflict"
            ):
                raise ValueError("Socket ownership conflicts with this workspace.")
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
        return canonical_host_key(binding.host_public_key)

    def existing_binding(self, conn, identity, binding, socket_id):
        claimed = self.canonical_claim(conn, socket_id)
        if claimed is not None:
            if (
                claimed["target_id"] is not None
                or claimed["user_id"] != identity.user_id
                or claimed["workspace_id"] != identity.workspace_id
            ):
                raise ValueError("此环境已登记或不可用，请在环境列表核对。")
            return claimed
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
            socket_id = self.policy_socket(conn, binding, identity.user_id, identity.workspace_id)
            self.existing_binding(conn, identity, binding, socket_id)
            return socket_id

    def enroll_verified(self, identity, label, binding, operation, remember=None):
        """Atomically publish a verified connection in its owner's workspace."""
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity, recent=True)
            socket_id = self.policy_socket(conn, binding, identity.user_id, identity.workspace_id)
            self.existing_binding(conn, identity, binding, socket_id)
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
        socket_id = self.policy_socket(conn, binding, user_id, workspace["id"])
        claimed = self.canonical_claim(conn, socket_id)
        if claimed is not None:
            if claimed["user_id"] != user_id or claimed["workspace_id"] != workspace["id"]:
                raise ValueError("Socket ownership conflicts with this workspace.")
            return claimed["id"]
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
            ) and self.verified_claim(conn, existing["id"]):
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
        if socket_id:
            conn.execute("INSERT INTO socket_claims VALUES (?,?)", (socket_id, ident))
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
                if self.verified_claim(conn, row["id"])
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
        if not row or not self.verified_claim(conn, row["id"]):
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

    def owned(self, conn, identity: CentralIdentity, target_id: str):
        if self.local:
            try:
                local = self.local.owned(conn, identity, target_id)
            except Conflict:
                raise KeyError("Local target unavailable") from None
            if local:
                return local
        return self.owned_ssh(conn, identity, target_id)

    @staticmethod
    def owned_ssh(conn, identity: CentralIdentity, target_id: str):
        row = conn.execute(
            """SELECT b.* FROM approved_bindings b JOIN targets t ON t.id=b.target_id AND t.workspace_id=b.workspace_id
            JOIN target_grants g ON g.target_id=t.id AND g.workspace_id=t.workspace_id AND g.user_id=b.user_id
            WHERE t.id=? AND b.workspace_id=? AND b.user_id=? AND b.enabled=1 AND t.status!='disabled' AND g.role='owner'""",
            (target_id, identity.workspace_id, identity.user_id),
        ).fetchone()
        if not row or not TargetRegistry.verified_claim(conn, row["id"]):
            raise KeyError("Target unavailable")
        return row

    def require_saved_restore(self, conn, identity, target_id):
        """Existing Web session can restore only a previously verified owner SSH binding."""
        self.require_active(conn, identity)
        self.owned_ssh(conn, identity, target_id)
        verified = conn.execute(
            "SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?", (target_id,)
        ).fetchone()[0]
        latest = conn.execute(
            """SELECT created_at,error_code FROM connection_attempts
               WHERE target_id=? ORDER BY created_at DESC LIMIT 1""",
            (target_id,),
        ).fetchone()
        if verified is None or (
            latest and latest["error_code"] and latest["created_at"] >= identity.issued_at
        ):
            raise PermissionError("Saved environment restoration unavailable")
        return verified

    def resolve(
        self, identity: CentralIdentity, target_id: str, *, saved_restore=False
    ) -> ApprovedSSHBinding:
        with self.repo.db() as conn:
            if saved_restore:
                self.require_saved_restore(conn, identity, target_id)
            else:
                self.require_active(conn, identity, recent=True)
            binding = self.binding(self.owned_ssh(conn, identity, target_id))
            if self.direct_hosts is not None or binding.windows or self.windows_hosts:
                try:
                    self.policy_socket(conn, binding, identity.user_id, identity.workspace_id)
                except ValueError:
                    raise Conflict("SSH 主机信任配置已变化，请核对当前公钥。") from None
            return self.transport_binding(binding)

    def revoke(self, approval_id: str) -> None:
        """Trusted local revocation; old approvals cannot be rebound or re-enabled."""
        with self.repo.db(write=True) as conn:
            row = conn.execute("SELECT * FROM approved_bindings WHERE id=?", (approval_id,)).fetchone()
            if not row:
                raise KeyError("Approval unavailable")
            if not row["enabled"]:
                return
            conn.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (approval_id,))
            self.repo.audit_event(conn, None, "binding.revoke", "success", approval_id)
            if row["target_id"]:
                conn.execute("UPDATE targets SET status='disabled' WHERE id=?", (row["target_id"],))
