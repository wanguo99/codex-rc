"""M3 internal target approval and owner claim. No network or Web route here."""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import replace
from pathlib import Path
from time import time
from typing import Literal
from uuid import uuid4

import asyncssh

from ..domain import Conflict
from .connection_attempts import MANUAL_DISCONNECT, is_verified_loss, latest_attempt
from .trusted_hosts import DirectSSHHosts, canonical_host_key, load_system_loopback_key
from .ownership import active_inventory, has_policy

from .repository import MAX_SSH_TARGETS, WebIdentity, StateRepository
from .ssh_connector import (
    ApprovedSSHBinding,
    LINUX_DEFAULT_SOCKET_SUFFIX,
    SSHEndpoint,
    WINDOWS_DEFAULT_SOCKET,
)
from .web_identity import authorized_session

SavedRestore = Literal["automatic", "explicit", "recovery"]


class SavedCredentialsUnavailable(Conflict):
    code = "SAVED_SSH_CREDENTIALS_UNAVAILABLE"


class TargetRegistry:
    def __init__(
        self,
        repo: StateRepository,
        *,
        direct_hosts=None,
        windows_hosts=None,
        local_guard=None,
        self_ssh=None,
        remote_guard=None,
    ):
        self.repo = repo
        if self_ssh and direct_hosts is None:
            raise ValueError("Self SSH requires pinned SSH.")
        if self_ssh and direct_hosts.get(self_ssh.endpoint) not in direct_hosts.loopback_keys:
            raise ValueError("Self SSH must pin the deployment host's SSH identity.")
        self.self_ssh = self_ssh
        self.remote_guard = remote_guard
        self.direct_hosts = direct_hosts
        self.local_guard = local_guard or direct_hosts
        self.windows_hosts = {
            endpoint: canonical_host_key(key) for endpoint, key in (windows_hosts or {}).items()
        }
        self.windows_keys = frozenset(self.windows_hosts.values())

    def windows_key(self, endpoint):
        if endpoint in self.windows_hosts:
            return self.windows_hosts[endpoint]
        hosts = self.direct_hosts
        if hosts and hosts.first_use and not hosts.configured_pin(endpoint)[0]:
            return hosts.first_use.windows_key(endpoint)
        return None

    @staticmethod
    def require_active(conn, identity: WebIdentity):
        if not authorized_session(conn, identity):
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

    @staticmethod
    def _service_account(username, *, require_canonical_name=True):
        import pwd

        try:
            uid = os.geteuid()
            return (not require_canonical_name or username == pwd.getpwuid(uid).pw_name) and pwd.getpwnam(
                username
            ).pw_uid == uid
        except KeyError:
            return False

    def enrollment_socket(self, endpoint, username):
        """Choose the configured alias only for new enrollments. Never rewrite saved bindings."""
        grant = self.self_ssh
        if grant and grant.endpoint == endpoint and self._service_account(username):
            return str(grant.socket)
        return f"/home/{username}{LINUX_DEFAULT_SOCKET_SUFFIX}"

    def _eligible_service_account(self, conn, binding, user, workspace):
        grant = self.self_ssh
        return bool(
            grant
            and (binding.address, binding.port) == grant.endpoint
            and self.canonical_key(binding) in self.direct_hosts.loopback_keys
            and self._service_account(binding.username)
            and conn.execute(
                """SELECT 1 FROM users u JOIN memberships m ON m.user_id=u.id
                   WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND m.workspace_id=?""",
                (user, workspace),
            ).fetchone()
        )

    def _verified_self_socket(self, binding):
        grant = self.self_ssh
        path = Path(binding.socket_path)
        if path != grant.socket:
            return None
        uid = os.geteuid()
        try:
            resolved = path.resolve(strict=True)
            parent = path.parent.resolve(strict=True)
            alias = path.lstat()
            if alias.st_uid != uid:
                return None
            late_native = resolved == grant.late_native_socket
            if late_native:
                if (
                    parent != grant.canonical_socket.parent
                    or not stat.S_ISLNK(alias.st_mode)
                    or path.readlink() != resolved
                    or stat.S_IMODE(resolved.parent.lstat().st_mode) != 0o700
                ):
                    return None
            elif resolved != grant.canonical_socket:
                return None
            for directory_path in {parent, resolved.parent}:
                directory = directory_path.lstat()
                if (
                    not stat.S_ISDIR(directory.st_mode)
                    or directory.st_uid != uid
                    or directory.st_mode & 0o022
                ):
                    return None
            info = resolved.lstat()
            if (
                stat.S_ISSOCK(info.st_mode)
                and info.st_uid == uid
                and not info.st_mode & 0o022
                and (not late_native or stat.S_IMODE(info.st_mode) == 0o600)
            ):
                return resolved
        except (OSError, RuntimeError):
            pass
        return None

    def uses_self_socket(self, binding) -> bool:
        grant = self.self_ssh
        return bool(
            grant
            and (binding.address, binding.port) == grant.endpoint
            and not self.direct_hosts.allows_account(binding)
        )

    def transport_binding(self, binding):
        # Only called after policy_socket has verified the owner, pin and exact
        # configured alias. Never let an alias redirect the live transport.
        if self.uses_self_socket(binding):
            if (socket := self._verified_self_socket(binding)) is None:
                raise Conflict("本机 SSH 账号的 Codex 控制 Socket 尚未就绪或路径已变化。")
            return replace(binding, socket_path=str(socket), service_uid=os.geteuid())
        return binding

    def policy_socket(self, conn, binding, user, workspace):
        endpoint = binding.address, binding.port
        key = self.canonical_key(binding)
        if self.remote_guard is not None and not self.remote_guard.allows(binding):
            raise Conflict("Windows 宿主仅允许连接可核验的远程 SSH 目标。请检查主机公钥和地址。")
        if binding.windows:
            if (
                self.windows_key(endpoint) != key
                or self.local_guard is None
                or self.local_guard.is_local(binding)
                or has_policy(conn)
            ):
                raise Conflict("此 Windows 环境不在可信 SSH 范围内，或当前部署启用了独立 Socket 归属策略。")
            return None
        if (
            self.windows_key(endpoint)
            or key in self.windows_keys
            or (
                self.direct_hosts
                and self.direct_hosts.first_use
                and key in self.direct_hosts.first_use.windows_pins.values()
            )
        ):
            raise Conflict("此主机已配置为 Windows 原生环境。")
        if self.direct_hosts is not None:
            if self.direct_hosts.get(endpoint) != key:
                raise ValueError("The SSH endpoint is outside the trusted direct-enrollment boundary.")
            allowed = self.direct_hosts.allows_account(binding)
            if not allowed:
                if not self._eligible_service_account(conn, binding, user, workspace):
                    raise Conflict("无法核验本机 SSH 账号，请核对回环地址、可信主机公钥和 SSH 用户名。")
                if self._verified_self_socket(binding) is None:
                    raise Conflict("本机 SSH 账号的 Codex 控制 Socket 尚未就绪或路径已变化。")
        elif sys.platform == "linux" and self._service_account(
            binding.username, require_canonical_name=False
        ):
            # Manual approvals cannot substitute for the pinned service Socket.
            # A matching login (including a UID alias) alone says nothing about a remote host.
            guard = self.local_guard or DirectSSHHosts({})
            if guard.is_local(binding) or key == load_system_loopback_key():
                raise ValueError("本机 SSH 账号与 RC 进程同 UID 时须启用 ssh_direct_only 并核验固定 Socket。")
        inventory = active_inventory(conn)
        if not inventory:
            return None
        status, _, owner = inventory.assess(binding, user, workspace)
        if status != "confirmed":
            raise ValueError("Socket ownership has not been verified for this workspace.")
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

    def request(self, identity: WebIdentity, label: str, endpoint: SSHEndpoint):
        label = self.label(label)
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity)
            if self.remote_guard is not None:
                raise ValueError("Windows hosts require a verified SSH pin for direct enrollment.")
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

    def requests(self, identity: WebIdentity):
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

    def cancel_request(self, identity: WebIdentity, ident: str):
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity)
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

    def owner_binding(self, conn, binding, user, workspace):
        # Different owners may independently authenticate the exact same SSH
        # destination. A conflicting pin, account or alias is not a match.
        key = self.canonical_key(binding)
        rows = conn.execute(
            """SELECT * FROM approved_bindings WHERE enabled=1 AND socket_path=?
            AND ((address=? AND port=?) OR substr(host_key,1,80)=?)""",
            (binding.socket_path, binding.address, binding.port, key),
        )
        owned = None
        for row in rows:
            if (
                row["address"] != binding.address
                or row["port"] != binding.port
                or row["linux_user"] != binding.username
                or row["host_key"][:80] != key
            ):
                raise ValueError("此环境已登记或不可用，请在环境列表核对。")
            if row["user_id"] == user and row["workspace_id"] == workspace:
                owned = row
        return owned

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
        row = self.owner_binding(conn, binding, identity.user_id, identity.workspace_id)
        if row and row["target_id"] is not None:
            raise ValueError("此环境已登记或不可用，请在环境列表核对。")
        return row

    def check_enrollment(self, identity, binding):
        with self.repo.db() as conn:
            self.require_active(conn, identity)
            socket_id = self.policy_socket(conn, binding, identity.user_id, identity.workspace_id)
            self.existing_binding(conn, identity, binding, socket_id)
            return socket_id

    def enroll_verified(self, identity, label, binding, operation, remember=None):
        """Atomically publish a verified connection in its owner's workspace."""
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity)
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
        existing = self.owner_binding(conn, binding, user_id, workspace["id"])
        if existing:
            if self.verified_claim(conn, existing["id"]):
                return existing["id"]
            raise ValueError("Destination already has an active binding")
        if (
            conn.execute(
                "SELECT COUNT(*) FROM approved_bindings WHERE user_id=? AND enabled=1", (user_id,)
            ).fetchone()[0]
            >= MAX_SSH_TARGETS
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

    def available(self, identity: WebIdentity):
        with self.repo.db() as conn:
            self.require_active(conn, identity)
            return [
                self.view(row)
                for row in conn.execute(
                    """SELECT b.* FROM approved_bindings b LEFT JOIN targets t ON t.id=b.target_id AND t.workspace_id=b.workspace_id
                       WHERE b.workspace_id=? AND b.user_id=? AND b.enabled=1
                       AND (b.target_id IS NULL OR t.kind='ssh') ORDER BY b.label,b.id""",
                    (identity.workspace_id, identity.user_id),
                )
                if self.verified_claim(conn, row["id"])
            ]

    def claim(self, identity: WebIdentity, approval_id: str) -> str:
        """Claim an immutable approved binding; no user-supplied endpoint fields."""
        with self.repo.db(write=True) as conn:
            self.require_active(conn, identity)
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
                """SELECT COUNT(*) FROM target_grants g JOIN targets t ON t.id=g.target_id AND t.workspace_id=g.workspace_id
                   WHERE g.workspace_id=? AND g.user_id=? AND t.kind='ssh'""",
                (identity.workspace_id, identity.user_id),
            ).fetchone()[0]
            >= MAX_SSH_TARGETS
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

    def owned(self, conn, identity: WebIdentity, target_id: str):
        return self.owned_ssh(conn, identity, target_id)

    @staticmethod
    def owned_ssh(conn, identity: WebIdentity, target_id: str):
        row = conn.execute(
            """SELECT b.* FROM approved_bindings b JOIN targets t ON t.id=b.target_id AND t.workspace_id=b.workspace_id
            JOIN target_grants g ON g.target_id=t.id AND g.workspace_id=t.workspace_id AND g.user_id=b.user_id
            WHERE t.id=? AND t.kind='ssh' AND b.workspace_id=? AND b.user_id=? AND b.enabled=1 AND t.status!='disabled' AND g.role='owner'""",
            (target_id, identity.workspace_id, identity.user_id),
        ).fetchone()
        if not row or not TargetRegistry.verified_claim(conn, row["id"]):
            raise KeyError("Target unavailable")
        return row

    def require_saved_restore(self, conn, identity, target_id, *, mode: SavedRestore = "automatic"):
        """Existing Web session can restore only a previously verified owner SSH binding."""
        self.require_active(conn, identity)
        self.owned_ssh(conn, identity, target_id)
        verified = conn.execute(
            "SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?", (target_id,)
        ).fetchone()[0]
        if mode != "explicit":
            from .device_recovery import import_pending, read

            if import_pending(conn, identity, target_id):
                raise PermissionError("Saved environment restoration unavailable")
            policy = read(conn, identity, target_id)
            if policy and (
                policy["policy"] == "disabled" or (policy["policy"] == "enabled" and mode == "automatic")
            ):
                raise PermissionError("Saved environment restoration unavailable")
        # A login or workspace subscription cannot retry a failed handshake.
        # The runtime alone can continue a bounded recovery it already started.
        if verified is None:
            if mode == "explicit":
                raise SavedCredentialsUnavailable("请在详情中验证并保存此连接的 SSH 凭据。")
            raise PermissionError("Saved environment restoration unavailable")
        # Failed explicit reconnects must not obscure the owner's last stop.
        # Order by insertion so a late result from an older attempt cannot clear it.
        if mode != "explicit":
            intent = conn.execute(
                """SELECT error_code FROM connection_attempts WHERE target_id=?
                AND (verified_at IS NOT NULL OR error_code=?) ORDER BY rowid DESC LIMIT 1""",
                (target_id, MANUAL_DISCONNECT),
            ).fetchone()
            if intent and intent["error_code"] == MANUAL_DISCONNECT:
                raise PermissionError("Saved environment restoration unavailable")
        latest = latest_attempt(conn, target_id) if mode == "automatic" else None
        if latest and latest["error_code"] and not is_verified_loss(latest):
            # Each login creates a device. Password confirmation updates issued_at
            # on the same device and must not override its explicit disconnect.
            login_at = conn.execute(
                "SELECT created_at FROM devices WHERE id=? AND user_id=?",
                (identity.device_id, identity.user_id),
            ).fetchone()[0]
            if latest["created_at"] >= login_at:
                raise PermissionError("Saved environment restoration unavailable")
        return verified

    def resolve(
        self, identity: WebIdentity, target_id: str, *, saved_restore: SavedRestore | None = None
    ) -> ApprovedSSHBinding:
        with self.repo.db() as conn:
            if saved_restore:
                self.require_saved_restore(conn, identity, target_id, mode=saved_restore)
            else:
                self.require_active(conn, identity)
            binding = self.binding(self.owned_ssh(conn, identity, target_id))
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
