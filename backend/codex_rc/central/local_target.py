"""A deployment-owned Linux Socket in the Central target registry."""

from contextlib import closing, contextmanager
import hashlib
import hmac
import os
import pwd
import sqlite3
import stat
from pathlib import Path
from time import time
from uuid import UUID, uuid4

from fastapi import HTTPException, Request

from ..domain import Conflict
from ..schemas import AcceptedResponse
from .config import private_file, validate_private_dir
from .ownership import active_inventory
from .repository import LOCAL_TARGET_SCHEMA_VERSION
from .schemas import LocalConnect, LocalLegacyOperations, LocalOperationReview, TargetView
from .ssh_connector import ApprovedSSHBinding


def has_bindings_table(db):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_bindings'").fetchone()
        is not None
    )


def active_bindings(db):
    if not has_bindings_table(db):
        return []
    return db.execute(
        """SELECT l.* FROM local_bindings l JOIN targets t ON t.id=l.target_id
           WHERE t.status!='disabled'"""
    ).fetchall()


class LocalTarget:
    def __init__(self, config, repo, *, direct_hosts=None):
        self.config = config
        self.repo = repo
        self.uid = os.geteuid()
        self.username = pwd.getpwuid(self.uid).pw_name
        self.socket = config.socket.resolve()
        self.direct_hosts = direct_hosts
        if direct_hosts is not None and not direct_hosts.loopback_keys:
            raise ValueError("Direct SSH with Local requires a pinned loopback host key.")
        self.identity = hashlib.sha256(f"{self.uid}\0{self.socket}".encode()).hexdigest()
        with repo.db(write=True) as db:
            if not db.execute("SELECT 1 FROM users WHERE id=?", (config.owner,)).fetchone():
                raise ValueError("The configured Local owner does not exist in Central.")
            repo.upgrade(db, LOCAL_TARGET_SCHEMA_VERSION)
            rows = active_bindings(db)
            if any((row["user_id"], row["socket_identity"]) != (config.owner, self.identity) for row in rows):
                raise ValueError("Revoke the prior Local target before changing its owner or Socket.")
            try:
                self.check_reservation(db)
            except Conflict as exc:
                raise ValueError(str(exc)) from None

    def check_reservation(self, db, workspace=None):
        inventory = active_inventory(db)
        if inventory:
            local = inventory.local
            if (
                not local
                or (local.user, local.linux_user) != (self.config.owner, self.username)
                or (workspace and workspace != local.workspace)
                or Path(local.local_socket).resolve() != self.socket
            ):
                raise Conflict("部署的本机归属清单与当前配置不一致。")
            if db.execute(
                """SELECT 1 FROM socket_claims c JOIN approved_bindings b ON b.id=c.binding_id
                   WHERE c.socket_id=? AND b.enabled=1""",
                (local.socket_id,),
            ).fetchone():
                raise Conflict("此本机 Socket 已有 SSH 绑定，须先核对并撤销重复绑定。")
        else:
            for row in db.execute("SELECT * FROM approved_bindings WHERE enabled=1"):
                binding = ApprovedSSHBinding(
                    row["address"], row["port"], row["linux_user"], row["socket_path"], row["host_key"]
                )
                if binding.windows:
                    continue  # The Windows transport checks its separate host trust before connecting.
                if self.direct_hosts is None:
                    raise Conflict("已核准的 SSH 环境与本机接入共存时需要核验 Socket 归属。")
                if not self.permits_ssh(binding):
                    raise Conflict("已有 SSH 环境与本机归属冲突。")

    def permits_ssh(self, binding):
        if not self.direct_hosts.is_local(binding):
            return True
        try:
            socket = self.socket.stat()
        except FileNotFoundError:
            socket = None
        if socket and (
            not stat.S_ISSOCK(socket.st_mode) or socket.st_uid != self.uid or socket.st_mode & 0o022
        ):
            return False
        return (
            self.direct_hosts.allows_account(binding) and Path(binding.socket_path).resolve() != self.socket
        )

    def enabled_for(self, owner, db=None):
        if owner.user_id != self.config.owner or owner.platform_role != "admin":
            return False
        return (
            db is None
            or db.execute(
                "SELECT 1 FROM users WHERE id=? AND enabled=1 AND platform_role='admin'", (owner.user_id,)
            ).fetchone()
            is not None
        )

    def owned(self, db, owner, ident):
        if not self.enabled_for(owner, db):
            return None
        row = db.execute(
            """SELECT l.target_id AS id,l.target_id,t.label FROM local_bindings l
               JOIN targets t ON t.id=l.target_id AND t.workspace_id=l.workspace_id
               JOIN target_grants g ON g.target_id=t.id AND g.workspace_id=t.workspace_id AND g.user_id=l.user_id
               WHERE t.id=? AND t.kind='local' AND t.status!='disabled' AND g.role='owner'
               AND l.workspace_id=? AND l.user_id=? AND l.socket_identity=?""",
            (ident, owner.workspace_id, owner.user_id, self.identity),
        ).fetchone()
        if row:
            self.check_reservation(db, owner.workspace_id)
        return dict(row, kind="local") if row else None

    @contextmanager
    def legacy(self):
        path = self.config.legacy_db
        if path is None:
            yield None
            return
        validate_private_dir(path.parent)
        private_file(path)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM schema_migrations WHERE version=1").fetchone():
                raise ValueError("Legacy Local database is invalid.")
            yield db

    def claim(self, owner, registry):
        with self.repo.db(write=True) as db:
            registry.require_active(db, owner, recent=True)
            if not self.enabled_for(owner, db):
                raise KeyError("Local target unavailable")
            self.check_reservation(db, owner.workspace_id)
            row = next(iter(active_bindings(db)), None)
            if row:
                if not self.owned(db, owner, row["target_id"]):
                    raise Conflict("本机目标的归属已变化。")
                return row["target_id"]
            if (
                db.execute(
                    "SELECT COUNT(*) FROM target_grants WHERE workspace_id=? AND user_id=?",
                    (owner.workspace_id, owner.user_id),
                ).fetchone()[0]
                >= 100
            ):
                raise Conflict("已达到环境数量上限。")
            target = str(uuid4())
            db.execute(
                "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES (?,?,?,'local','unconfigured',?)",
                (target, owner.workspace_id, "本机（Local）", time()),
            )
            db.execute(
                "INSERT INTO target_grants VALUES (?,?,?,'owner')",
                (owner.workspace_id, target, owner.user_id),
            )
            db.execute(
                "INSERT INTO local_bindings(target_id,workspace_id,user_id,socket_identity) VALUES (?,?,?,?)",
                (target, owner.workspace_id, owner.user_id, self.identity),
            )
            self.import_operations(db, owner)
            self.repo.audit_event(db, owner, "target.local_add", "success", target)
            return target

    def import_operations(self, db, owner):
        with self.legacy() as source:
            if source is None:
                return
            key = self.source_key(source)
            db.execute("INSERT OR IGNORE INTO local_legacy_sources VALUES (?,?)", (key, owner.user_id))
            if (
                db.execute("SELECT user_id FROM local_legacy_sources WHERE source_key=?", (key,)).fetchone()[
                    0
                ]
                != owner.user_id
            ):
                raise Conflict("旧 Local 数据已经绑定原网页账号。")
            # Only the old shared-login owner's devices can be attributed to a Central user.
            devices = {
                "central:" + row[0]
                for row in db.execute("SELECT id FROM devices WHERE user_id=?", (owner.user_id,))
            }
            for ident, device, state, updated in source.execute(
                "SELECT id,device,state,updated FROM operations"
            ):
                if device not in devices:
                    if state in {"unknown", "submitting", "awaiting_confirmation"}:
                        raise Conflict("旧 Local 数据存在无法归属的未决操作，须先在原部署核对。")
                    continue
                try:
                    ident = str(UUID(ident))
                except (ValueError, TypeError):
                    raise ValueError("Legacy operation ID is invalid.") from None
                db.execute(
                    "INSERT OR IGNORE INTO local_legacy_operations VALUES (?,?,?,?,NULL)",
                    (
                        owner.user_id,
                        ident,
                        updated,
                        int(state in {"unknown", "submitting", "awaiting_confirmation"}),
                    ),
                )

    @staticmethod
    def source_key(source):
        row = source.execute("SELECT value FROM rc_metadata WHERE key='preference_scope_secret'").fetchone()
        if not row or len(row[0]) != 64:
            raise ValueError("Legacy Local preference scope key is unavailable.")
        return hashlib.sha256(bytes.fromhex(row[0])).hexdigest()

    def preference_source(self, account):
        with self.legacy() as source:
            if source is None:
                return None
            marker = source.execute(
                "SELECT value FROM rc_metadata WHERE key='preference_scope_secret'"
            ).fetchone()
            source_key = self.source_key(source)
            scope = hmac.digest(bytes.fromhex(marker[0]), account.encode(), "sha256").hex()
            row = source.execute("SELECT revision,data FROM preferences WHERE scope=?", (scope,)).fetchone()
        return (source_key, *row) if row is not None else None


def install_local_target_routes(app, connections, require):
    from .runtime import ConnectionLimit

    registry = connections.registry

    def local_owner(request, *, recent=False):
        owner = require(request, recent=recent)
        local = registry.local
        if local is None or not local.enabled_for(owner):
            raise KeyError("Local target unavailable")
        return owner, local

    @app.post("/api/v2/local-target/connect", response_model=TargetView, status_code=202)
    async def connect(body: LocalConnect, request: Request):
        owner, local = local_owner(request, recent=True)
        target = local.claim(owner, registry)
        try:
            connections.start(owner, target, str(body.operationId), None, local=True)
        except ConnectionLimit:
            raise HTTPException(429, "已达到连接或验证次数上限，请稍后再试。") from None
        return connections.target_views(owner, target)[0]

    @app.post("/api/v2/local-target/disconnect", response_model=AcceptedResponse)
    async def disconnect(request: Request):
        owner, local = local_owner(request)
        with registry.repo.db() as db:
            registry.require_active(db, owner)
            row = next(iter(active_bindings(db)), None)
            if not row or not local.owned(db, owner, row["target_id"]):
                raise KeyError("Local target unavailable")
        await connections.stop(row["target_id"])
        registry.repo.audit(owner, "target.disconnect", "success", row["target_id"])
        return {"accepted": True}

    @app.get("/api/v2/local-target/legacy-operations", response_model=LocalLegacyOperations)
    async def legacy_operations(request: Request):
        owner, local = local_owner(request)
        with registry.repo.db() as db:
            registry.require_active(db, owner)
            if not local.enabled_for(owner, db):
                raise KeyError("Local target unavailable")
            rows = db.execute(
                """SELECT operation_id,updated FROM local_legacy_operations WHERE user_id=?
                   AND unresolved=1 AND reviewed_at IS NULL ORDER BY updated,operation_id LIMIT 100""",
                (owner.user_id,),
            ).fetchall()
        return {"items": [{"operationId": r[0], "updatedAt": r[1]} for r in rows]}

    @app.post("/api/v2/local-target/legacy-operations/{operation_id}/review", response_model=AcceptedResponse)
    async def review(operation_id: UUID, body: LocalOperationReview, request: Request):
        owner, local = local_owner(request, recent=True)
        with registry.repo.db(write=True) as db:
            registry.require_active(db, owner, recent=True)
            if not local.enabled_for(owner, db):
                raise KeyError("Local target unavailable")
            if not db.execute(
                """UPDATE local_legacy_operations SET reviewed_at=COALESCE(reviewed_at,?)
                   WHERE user_id=? AND operation_id=? AND unresolved=1""",
                (time(), owner.user_id, str(operation_id)),
            ).rowcount:
                raise KeyError("Local operation unavailable")
            registry.repo.audit_event(
                db, owner, "target.local_legacy_review", "success", operation=str(operation_id)
            )
        return {"accepted": True}
