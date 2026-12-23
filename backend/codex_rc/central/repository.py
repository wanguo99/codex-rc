"""Transactional, independent central storage and object-scoped queries."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import RLock
from time import time
from uuid import uuid4

from .config import private_file, validate_private_dir
from ..prompt_library import PROMPT_TABLE
from .ownership import has_policy
from .web_identity import CentralIdentity, authorized_session

from .. import audit as audit_log
from ..platform import host

MAX_SSH_TARGETS = 128
APPLICATION_ID = 0x43524332

BASE_SCHEMA_VERSION = 18
SCHEMA_VERSION = 25
MIGRATIONS = {
    1: (
        """CREATE TABLE users (
            id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            platform_role TEXT NOT NULL CHECK(platform_role IN ('admin','user')),
            enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), created_at REAL NOT NULL
        )""",
        """CREATE TABLE workspaces (
            id TEXT PRIMARY KEY, owner_id TEXT NOT NULL UNIQUE REFERENCES users(id), label TEXT NOT NULL
        )""",
        """CREATE TABLE memberships (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id), user_id TEXT NOT NULL REFERENCES users(id),
            role TEXT NOT NULL CHECK(role IN ('owner')), PRIMARY KEY(workspace_id,user_id)
        )""",
        """CREATE TABLE devices (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), created_at REAL NOT NULL,
            revoked_at REAL, UNIQUE(id,user_id)
        )""",
        """CREATE TABLE web_sessions (
            digest TEXT PRIMARY KEY, user_id TEXT NOT NULL, device_id TEXT NOT NULL,
            issued_at REAL NOT NULL, expires_at REAL NOT NULL,
            FOREIGN KEY(device_id,user_id) REFERENCES devices(id,user_id)
        )""",
        "CREATE INDEX web_sessions_device ON web_sessions(device_id)",
    ),
    2: (
        """CREATE TABLE targets (
            id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            label TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('local','ssh')),
            status TEXT NOT NULL CHECK(status IN ('unconfigured','disabled')),
            created_at REAL NOT NULL, UNIQUE(workspace_id,id)
        )""",
        """CREATE TABLE target_grants (
            workspace_id TEXT NOT NULL, target_id TEXT NOT NULL, user_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('owner','read')),
            PRIMARY KEY(workspace_id,target_id,user_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
        )""",
        """CREATE TABLE audit (
            id INTEGER PRIMARY KEY, user_id TEXT, device_id TEXT, action TEXT NOT NULL,
            object_id TEXT, outcome TEXT NOT NULL, created_at REAL NOT NULL
        )""",
    ),
    3: (
        """CREATE TABLE approved_bindings (
            id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            label TEXT NOT NULL, address TEXT NOT NULL, port INTEGER NOT NULL CHECK(port BETWEEN 1 AND 65535),
            linux_user TEXT NOT NULL, socket_path TEXT NOT NULL, host_key TEXT NOT NULL,
            enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), target_id TEXT UNIQUE, created_at REAL NOT NULL,
            UNIQUE(id,workspace_id,user_id), UNIQUE(target_id,id,workspace_id,user_id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id)
        )""",
        "CREATE INDEX approved_bindings_owner ON approved_bindings(workspace_id,user_id,enabled)",
        """CREATE TRIGGER approved_binding_immutable BEFORE UPDATE OF id,workspace_id,user_id,address,port,
            linux_user,socket_path,host_key ON approved_bindings BEGIN
            SELECT RAISE(ABORT,'Approved binding identity is immutable'); END""",
        """CREATE TRIGGER approved_binding_no_reuse BEFORE UPDATE OF enabled,target_id ON approved_bindings
            WHEN (OLD.enabled=0 AND NEW.enabled=1) OR (OLD.target_id IS NOT NULL AND NEW.target_id IS NOT OLD.target_id)
            BEGIN SELECT RAISE(ABORT,'Approved binding cannot be reused'); END""",
        """CREATE TABLE vault_metadata (
            id INTEGER PRIMARY KEY CHECK(id=1), nonce BLOB NOT NULL, key_check BLOB NOT NULL
        )""",
        """CREATE TABLE target_credentials (
            target_id TEXT PRIMARY KEY, binding_id TEXT NOT NULL, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision>0), kind TEXT NOT NULL CHECK(kind IN ('dedicated','public_only')),
            public_key TEXT NOT NULL, nonce BLOB, ciphertext BLOB, updated_at REAL NOT NULL,
            CHECK((kind='dedicated' AND nonce IS NOT NULL AND ciphertext IS NOT NULL) OR
                  (kind='public_only' AND nonce IS NULL AND ciphertext IS NULL)),
            FOREIGN KEY(target_id,binding_id,workspace_id,user_id) REFERENCES approved_bindings(target_id,id,workspace_id,user_id),
            FOREIGN KEY(workspace_id,target_id,user_id) REFERENCES target_grants(workspace_id,target_id,user_id)
        )""",
    ),
    4: (
        """CREATE TABLE environment_requests (
            id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            label TEXT NOT NULL, address TEXT NOT NULL, port INTEGER NOT NULL,
            linux_user TEXT NOT NULL, socket_path TEXT NOT NULL, created_at REAL NOT NULL,
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id),
            UNIQUE(workspace_id,user_id,address,port,linux_user,socket_path)
        )""",
        # Ed25519 wire keys have a fixed 68-character base64 encoding. Ignore
        # optional OpenSSH comments when matching v3 records without changing
        # the immutable binding used as authenticated data by the vault.
        """CREATE TEMP TABLE ambiguous_approvals AS SELECT a.id FROM approved_bindings a
            JOIN approved_bindings b ON a.id != b.id AND a.socket_path=b.socket_path AND
            ((a.address=b.address AND a.port=b.port) OR substr(a.host_key,1,80)=substr(b.host_key,1,80))
            WHERE a.enabled=1 AND b.enabled=1""",
        """UPDATE targets SET status='disabled' WHERE id IN
            (SELECT target_id FROM approved_bindings JOIN ambiguous_approvals USING(id))""",
        "UPDATE approved_bindings SET enabled=0 WHERE id IN (SELECT id FROM ambiguous_approvals)",
        "DROP TABLE ambiguous_approvals",
        "CREATE UNIQUE INDEX binding_endpoint ON approved_bindings(address,port,socket_path) WHERE enabled=1",
        "CREATE UNIQUE INDEX binding_host_socket ON approved_bindings(substr(host_key,1,80),socket_path) WHERE enabled=1",
    ),
    5: (
        "ALTER TABLE targets ADD COLUMN config_revision INTEGER NOT NULL DEFAULT 1",
        """CREATE TABLE connection_attempts (
            target_id TEXT NOT NULL REFERENCES targets(id), operation_id TEXT NOT NULL,
            created_at REAL NOT NULL, verified_at REAL, error_code TEXT,
            PRIMARY KEY(target_id,operation_id)
        )""",
        "CREATE INDEX connection_attempt_time ON connection_attempts(target_id,created_at DESC)",
        """CREATE TABLE candidate_credentials (
            target_id TEXT PRIMARY KEY REFERENCES target_credentials(target_id) ON DELETE CASCADE,
            id TEXT NOT NULL UNIQUE, revision INTEGER NOT NULL, public_key TEXT NOT NULL,
            nonce BLOB NOT NULL, ciphertext BLOB NOT NULL
        )""",
    ),
    6: (
        """CREATE TABLE central_operations (
            target_id TEXT NOT NULL, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            operation_id TEXT NOT NULL, thread_id TEXT NOT NULL, action TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('submitting','confirmed','rejected','unknown')),
            created_at REAL NOT NULL, updated_at REAL NOT NULL, reviewed_at REAL,
            PRIMARY KEY(target_id,operation_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
        )""",
        "CREATE INDEX central_operations_owner ON central_operations(workspace_id,user_id,target_id,thread_id,updated_at)",
    ),
    7: (
        "ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN (0,1))",
    ),
    8: (
        "ALTER TABLE central_operations RENAME TO central_operations_v6",
        """CREATE TABLE central_operations (
            target_id TEXT NOT NULL, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            operation_id TEXT NOT NULL, thread_id TEXT NOT NULL, action TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
                ('submitting','awaiting_confirmation','confirmed','rejected','unknown')),
            created_at REAL NOT NULL, updated_at REAL NOT NULL, reviewed_at REAL,
            PRIMARY KEY(target_id,operation_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
        )""",
        "INSERT INTO central_operations SELECT * FROM central_operations_v6",
        "DROP TABLE central_operations_v6",
        "CREATE INDEX central_operations_owner ON central_operations(workspace_id,user_id,target_id,thread_id,updated_at)",
    ),
    9: (
        "CREATE INDEX central_operations_target_time ON central_operations(target_id,workspace_id,user_id,updated_at,operation_id)",
        """CREATE TABLE central_preferences (
            target_id TEXT NOT NULL, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            account_scope TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL,
            PRIMARY KEY(target_id,workspace_id,user_id,account_scope),
            FOREIGN KEY(workspace_id,target_id,user_id) REFERENCES target_grants(workspace_id,target_id,user_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE central_push_subscriptions (
            device_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, endpoint_digest TEXT NOT NULL UNIQUE, data TEXT NOT NULL,
            FOREIGN KEY(device_id,user_id) REFERENCES devices(id,user_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE central_push_mutes (
            device_id TEXT NOT NULL REFERENCES central_push_subscriptions(device_id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL, user_id TEXT NOT NULL, target_id TEXT NOT NULL, thread_id TEXT NOT NULL, account_scope TEXT NOT NULL,
            PRIMARY KEY(device_id,target_id,thread_id,account_scope),
            FOREIGN KEY(workspace_id,target_id,user_id) REFERENCES target_grants(workspace_id,target_id,user_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE central_push_key (id INTEGER PRIMARY KEY CHECK(id=1), nonce BLOB NOT NULL, ciphertext BLOB NOT NULL)""",
        """CREATE TRIGGER central_prefs_target_revoked AFTER UPDATE OF status ON targets WHEN NEW.status='disabled' BEGIN
            DELETE FROM central_preferences WHERE target_id=NEW.id;
            DELETE FROM central_push_mutes WHERE target_id=NEW.id;
        END""",
        """CREATE TRIGGER central_push_device_revoked AFTER UPDATE OF revoked_at ON devices WHEN NEW.revoked_at IS NOT NULL BEGIN
            DELETE FROM central_push_subscriptions WHERE device_id=NEW.id;
        END""",
    ),
    10: (
        """CREATE TABLE target_passwords (
            target_id TEXT PRIMARY KEY, binding_id TEXT NOT NULL, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
            revision TEXT NOT NULL, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL, updated_at REAL NOT NULL,
            FOREIGN KEY(target_id,binding_id,workspace_id,user_id) REFERENCES approved_bindings(target_id,id,workspace_id,user_id),
            FOREIGN KEY(workspace_id,target_id,user_id) REFERENCES target_grants(workspace_id,target_id,user_id) ON DELETE CASCADE
        )""",
        """CREATE TRIGGER target_password_revoked AFTER UPDATE OF status ON targets WHEN NEW.status='disabled' BEGIN
            DELETE FROM target_passwords WHERE target_id=NEW.id;
        END""",
    ),
    11: (PROMPT_TABLE,),
    12: (
        """CREATE TABLE socket_policy (
            id INTEGER PRIMARY KEY CHECK(id=1), revision TEXT NOT NULL, inventory TEXT NOT NULL, pins TEXT NOT NULL
        )""",
        """CREATE TABLE socket_claims (
            socket_id TEXT PRIMARY KEY, binding_id TEXT NOT NULL UNIQUE REFERENCES approved_bindings(id)
        )""",
        """CREATE TRIGGER release_socket_claim AFTER UPDATE OF enabled ON approved_bindings WHEN NEW.enabled=0
           BEGIN DELETE FROM socket_claims WHERE binding_id=NEW.id; END""",
    ),
    13: (
        "ALTER TABLE central_operations ADD COLUMN account_scope TEXT",
        "ALTER TABLE central_operations ADD COLUMN actor_device TEXT",
        "ALTER TABLE central_operations ADD COLUMN origin_epoch TEXT",
        """CREATE INDEX operation_account_time ON central_operations
           (workspace_id,user_id,target_id,account_scope,updated_at,operation_id)""",
        """CREATE INDEX operation_epoch_time ON central_operations
           (workspace_id,user_id,target_id,origin_epoch,updated_at,operation_id) WHERE account_scope IS NULL""",
    ),
    14: (
        "ALTER TABLE audit ADD COLUMN operation_id TEXT",
        """CREATE INDEX audit_operation ON audit(operation_id) WHERE operation_id IS NOT NULL""",
        """CREATE TABLE native_interaction_claims (
            fingerprint TEXT PRIMARY KEY, origin TEXT NOT NULL CHECK(origin IN ('local','central')),
            operation_id TEXT NOT NULL, created_at REAL NOT NULL
        )""",
        *(
            f"""CREATE TRIGGER audit_operation_{event.split()[0].lower()} AFTER {event} ON central_operations
                {condition} BEGIN
                INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at,operation_id)
                VALUES(NEW.user_id,NEW.actor_device,'thread.'||NEW.action,NEW.target_id,NEW.state,NEW.updated_at,NEW.operation_id);
            END"""
            for event, condition in (("INSERT", ""), ("UPDATE OF state", "WHEN OLD.state != NEW.state"))
        ),
    ),
    15: audit_log.migration("created_at"),
    16: (
        """CREATE TABLE web_auth_key(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL,
           nonce BLOB NOT NULL,wrapped BLOB NOT NULL)""",
        """CREATE TABLE vault_manifest(id INTEGER PRIMARY KEY CHECK(id=1),active INTEGER NOT NULL,
           pending INTEGER,decrypt_until REAL,pending_nonce BLOB,pending_check BLOB)""",
        "INSERT INTO vault_manifest(id,active) VALUES(1,1)",
        *(
            f"ALTER TABLE {table} ADD COLUMN key_version INTEGER NOT NULL DEFAULT 1"
            for table in ("target_credentials", "candidate_credentials", "target_passwords")
        ),
    ),
    17: (
        """CREATE TABLE account_tickets (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('invite','recovery')),
            username TEXT NOT NULL, subject TEXT REFERENCES users(id), issuer TEXT NOT NULL REFERENCES users(id),
            digest TEXT NOT NULL UNIQUE, expires REAL NOT NULL, UNIQUE(kind,username)
        )""",
        "ALTER TABLE devices ADD COLUMN label TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE devices ADD COLUMN last_seen REAL",
        """CREATE TRIGGER discard_account_tickets AFTER UPDATE OF enabled,password_hash ON users
           WHEN OLD.enabled!=NEW.enabled OR OLD.password_hash!=NEW.password_hash BEGIN
           DELETE FROM account_tickets WHERE subject=NEW.id OR (issuer=NEW.id AND NEW.enabled=0);
           END""",
        """CREATE TRIGGER claimed_invitation AFTER INSERT ON users BEGIN
           DELETE FROM account_tickets WHERE kind='invite' AND username=NEW.username;
           END""",
    ),
    18: (
        "ALTER TABLE users ADD COLUMN departed_at REAL",
        """CREATE TABLE revocations(kind TEXT NOT NULL, object_id TEXT NOT NULL, revoked REAL NOT NULL,
           PRIMARY KEY(kind,object_id))""",
        *(
            f"""CREATE TRIGGER record_revoked_{table} AFTER UPDATE OF {field} ON {table}
                WHEN {condition} BEGIN
                INSERT INTO revocations VALUES('{kind}',NEW.id,unixepoch())
                ON CONFLICT(kind,object_id) DO UPDATE SET revoked=excluded.revoked;
                END"""
            for table, field, kind, condition in (
                ("users", "enabled", "user", "OLD.enabled=1 AND NEW.enabled=0"),
                ("devices", "revoked_at", "device", "OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL"),
                ("approved_bindings", "enabled", "binding", "OLD.enabled=1 AND NEW.enabled=0"),
                ("targets", "status", "target", "OLD.status!='disabled' AND NEW.status='disabled'"),
            )
        ),
        """CREATE TRIGGER protect_departed_user BEFORE UPDATE ON users WHEN OLD.departed_at IS NOT NULL
           AND (NEW.enabled!=0 OR NEW.departed_at IS NOT OLD.departed_at OR NEW.platform_role!='user')
           BEGIN SELECT RAISE(ABORT,'Departed account is closed'); END""",
        """CREATE TRIGGER preserve_final_admin BEFORE UPDATE OF enabled,platform_role ON users
           WHEN OLD.enabled=1 AND OLD.platform_role='admin' AND (NEW.enabled=0 OR NEW.platform_role!='admin')
           AND NOT EXISTS(SELECT 1 FROM users WHERE id!=OLD.id AND enabled=1 AND platform_role='admin')
           BEGIN SELECT RAISE(ABORT,'Last platform administrator'); END""",
    ),
    19: (
        """CREATE TABLE local_bindings (
           target_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, user_id TEXT NOT NULL,
           socket_identity TEXT NOT NULL,
           FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
           FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id))""",
        """CREATE TABLE local_legacy_operations (
           user_id TEXT NOT NULL REFERENCES users(id), operation_id TEXT NOT NULL, updated REAL NOT NULL,
           unresolved INTEGER NOT NULL, reviewed_at REAL,
           PRIMARY KEY(user_id,operation_id))""",
        """CREATE TABLE local_preference_imports (
           user_id TEXT NOT NULL REFERENCES users(id), source_scope TEXT NOT NULL,
           PRIMARY KEY(user_id,source_scope))""",
        """CREATE TABLE local_legacy_sources (
           source_key TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id))""",
    ),
    20: (
        """CREATE TABLE account_recovery (
           user_id TEXT PRIMARY KEY REFERENCES users(id), code_digest TEXT UNIQUE,
           question TEXT, answer_hash TEXT,
           CHECK ((question IS NULL) = (answer_hash IS NULL)),
           CHECK (code_digest IS NOT NULL OR answer_hash IS NOT NULL))""",
        """CREATE TRIGGER discard_disabled_recovery AFTER UPDATE OF enabled ON users
           WHEN NEW.enabled=0 BEGIN DELETE FROM account_recovery WHERE user_id=NEW.id; END""",
    ),
    21: (
        """CREATE TABLE support_tickets (
            number INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
            requester_id TEXT NOT NULL REFERENCES users(id), request_id TEXT NOT NULL,
            title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 160),
            description TEXT NOT NULL CHECK(length(trim(description)) BETWEEN 1 AND 5000),
            category TEXT NOT NULL CHECK(category IN ('account','connection','session','feature','other')),
            priority TEXT NOT NULL CHECK(priority IN ('low','normal','high','urgent')),
            status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','in_progress','resolved','closed')),
            handler_id TEXT REFERENCES users(id), revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
            created_at REAL NOT NULL, updated_at REAL NOT NULL,
            UNIQUE(requester_id,request_id),
            CHECK(status NOT IN ('in_progress','resolved') OR handler_id IS NOT NULL))""",
        "CREATE INDEX support_tickets_owner ON support_tickets(requester_id,updated_at DESC,number DESC)",
        "CREATE INDEX support_tickets_status ON support_tickets(status,updated_at DESC,number DESC)",
        """CREATE TABLE support_ticket_events (
            ticket_id TEXT NOT NULL REFERENCES support_tickets(id), revision INTEGER NOT NULL,
            actor_id TEXT NOT NULL REFERENCES users(id),
            side TEXT NOT NULL CHECK(side IN ('requester','support')),
            kind TEXT NOT NULL CHECK(kind IN ('reply','claim','resolve','close','reopen')),
            body TEXT CHECK(body IS NULL OR length(trim(body)) BETWEEN 1 AND 5000),
            created_at REAL NOT NULL,
            PRIMARY KEY(ticket_id,revision),
            CHECK((kind='reply')=(body IS NOT NULL)))""",
    ),
    22: (
        "ALTER TABLE central_operations ADD COLUMN executor_id TEXT",
        """CREATE TABLE central_batches (
            target_id TEXT NOT NULL, batch_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL, user_id TEXT NOT NULL, actor_device TEXT NOT NULL,
            account_scope TEXT NOT NULL, origin_epoch TEXT NOT NULL, executor_id TEXT NOT NULL,
            action TEXT NOT NULL CHECK(action IN ('archive','unarchive','delete')),
            fingerprint TEXT NOT NULL, item_count INTEGER NOT NULL CHECK(item_count BETWEEN 1 AND 20),
            created_at REAL NOT NULL,
            PRIMARY KEY(target_id,batch_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
        )""",
        """CREATE TABLE central_batch_members (
            target_id TEXT NOT NULL, batch_id TEXT NOT NULL, position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 19),
            thread_id TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('pending','admitted','rejected','skipped')),
            updated_at REAL NOT NULL,
            PRIMARY KEY(target_id,batch_id,position),
            UNIQUE(target_id,operation_id), UNIQUE(target_id,batch_id,thread_id),
            FOREIGN KEY(target_id,batch_id) REFERENCES central_batches(target_id,batch_id)
        )""",
        """CREATE INDEX central_batch_unadmitted ON central_batch_members(target_id,decision)
           WHERE decision!='admitted'""",
        """CREATE INDEX central_operations_unresolved ON central_operations(target_id,thread_id,state)
           WHERE state IN ('submitting','awaiting_confirmation','unknown')""",
    ),
    23: (
        """CREATE TABLE target_recovery (
            workspace_id TEXT NOT NULL, user_id TEXT NOT NULL, target_id TEXT NOT NULL,
            policy TEXT NOT NULL CHECK(policy IN ('legacy','disabled','enabled')),
            revision INTEGER NOT NULL CHECK(revision>0), binding_digest TEXT,
            password_revision TEXT, key_revision INTEGER, operation_id TEXT,
            generation TEXT, step INTEGER NOT NULL DEFAULT 0 CHECK(step>=0),
            next_at REAL, start_claimed INTEGER NOT NULL DEFAULT 0 CHECK(start_claimed IN (0,1)),
            PRIMARY KEY(workspace_id,user_id,target_id),
            FOREIGN KEY(workspace_id,target_id) REFERENCES targets(workspace_id,id),
            FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id),
            CHECK(password_revision IS NULL OR key_revision IS NULL)
        )""",
    ),
    24: (
        """CREATE TABLE browser_logins (
        browser TEXT PRIMARY KEY,device_id TEXT NOT NULL UNIQUE,version TEXT NOT NULL,changed REAL NOT NULL
        )""",
        "UPDATE devices SET revoked_at=unixepoch() WHERE revoked_at IS NULL",
        "DELETE FROM web_sessions",
    ),
    25: (
        "DROP INDEX binding_endpoint",
        "DROP INDEX binding_host_socket",
        """CREATE UNIQUE INDEX binding_endpoint ON approved_bindings
           (address,port,socket_path,workspace_id,user_id) WHERE enabled=1""",
        """CREATE UNIQUE INDEX binding_host_socket ON approved_bindings
           (substr(host_key,1,80),socket_path,workspace_id,user_id) WHERE enabled=1""",
    ),
}


def revoke_user_devices(conn, user_id: str) -> None:
    """Revoke all current Web devices in the caller's account transaction."""
    conn.execute("UPDATE devices SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (time(), user_id))
    conn.execute("DELETE FROM web_sessions WHERE user_id=?", (user_id,))


class CentralRepository:
    def __init__(self, path: Path, *, serving=False):
        self.path = path
        self.lock = RLock()
        validate_private_dir(path.parent)
        if not path.exists():
            with host.create_private_exclusive(path):
                pass
        private_file(path)
        self.migrate(serving=serving)

    @staticmethod
    @contextmanager
    def inspect(path: Path):
        """Inspect a consistent snapshot without startup migration or journal recovery."""
        private_file(path)
        with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if (
                conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or not 1 <= version <= SCHEMA_VERSION
            ):
                raise ValueError("Unsupported Central database.")
            yield conn

    @contextmanager
    def db(self, *, write=False):
        with self.lock, closing(sqlite3.connect(self.path, timeout=3)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                if write:
                    conn.commit()
            except BaseException:
                if write:
                    conn.rollback()
                raise

    def migrate(self, *, serving=False):
        with self.db(write=True) as conn:
            if serving and 0 < conn.execute("PRAGMA user_version").fetchone()[0] < BASE_SCHEMA_VERSION:
                raise ValueError("Older Central storage requires explicit offline recovery.")
            self.upgrade(conn, min(BASE_SCHEMA_VERSION, SCHEMA_VERSION))

    @staticmethod
    def upgrade(conn, target, *, allow_upgrade=False):
        app_id = conn.execute("PRAGMA application_id").fetchone()[0]
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        if app_id != APPLICATION_ID and (app_id or version or tables):
            raise ValueError(
                "Central storage requires its own database; legacy storage is not imported automatically."
            )
        if not 0 <= version <= SCHEMA_VERSION or not 0 <= target <= SCHEMA_VERSION:
            raise ValueError("Unsupported central database schema.")
        if 0 < version < target and target >= 22 and not allow_upgrade:
            # First-time setup creates a base store before the Web tables. A
            # previously served database must be staged and upgraded offline.
            if (
                version != BASE_SCHEMA_VERSION
                or conn.execute(
                    "SELECT 1 FROM targets UNION ALL SELECT 1 FROM central_operations LIMIT 1"
                ).fetchone()
            ):
                raise ValueError(
                    f"Central schema {target} requires an explicit offline upgrade of a verified backup."
                )
        if app_id == 0:
            conn.execute(f"PRAGMA application_id={APPLICATION_ID}")
        for revision in range(version + 1, target + 1):
            for statement in MIGRATIONS[revision]:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version={revision}")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Central database relation check failed.")

    @staticmethod
    def user_view(row):
        return dict(
            id=row["id"],
            username=row["username"],
            platformRole=row["platform_role"],
            enabled=bool(row["enabled"]),
            createdAt=row["created_at"],
            departed="departed_at" in row.keys() and row["departed_at"] is not None,
            mustChangePassword=bool(row["must_change_password"])
            if "must_change_password" in row.keys()
            else False,
        )

    @staticmethod
    def insert_user(conn, username, password_hash, role, *, must_change_password=False):
        ident, workspace = str(uuid4()), str(uuid4())
        conn.execute(
            "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at) VALUES (?,?,?,?,1,?)",
            (ident, username, password_hash, role, time()),
        )
        if must_change_password:
            conn.execute("UPDATE users SET must_change_password=1 WHERE id=?", (ident,))
        conn.execute("INSERT INTO workspaces VALUES (?,?,?)", (workspace, ident, "个人工作区"))
        conn.execute("INSERT INTO memberships VALUES (?,?, 'owner')", (workspace, ident))
        return conn.execute("SELECT * FROM users WHERE id=?", (ident,)).fetchone()

    def bootstrap_admin(self, username: str, password_hash: str, *, must_change_password=False):
        with self.db(write=True) as conn:
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise ValueError("Central account already initialized.")
            return self.user_view(
                self.insert_user(
                    conn, username, password_hash, "admin", must_change_password=must_change_password
                )
            )

    def has_admin(self):
        with self.db() as conn:
            return bool(
                conn.execute("SELECT 1 FROM users WHERE platform_role='admin' AND enabled=1").fetchone()
            )

    @staticmethod
    def require_admin(conn, actor):
        if not authorized_session(conn, actor, admin=True):
            raise PermissionError("Administrator authorization changed.")

    def create_user(
        self,
        username: str,
        password_hash: str,
        actor: CentralIdentity | None = None,
        *,
        must_change_password=False,
        role="user",
    ):
        if role not in {"user", "admin"} or (role == "admin" and actor is None):
            raise ValueError("Invalid platform role.")
        with self.db(write=True) as conn:
            if actor is not None:
                self.require_admin(conn, actor)
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1000:
                raise ValueError("Central user capacity reached.")
            user = self.insert_user(
                conn, username, password_hash, role, must_change_password=must_change_password
            )
            self.audit_event(conn, actor, "user.create", "success", user["id"])
            if role == "admin":
                self.audit_event(conn, actor, "platform.promote", "success", user["id"])
            return self.user_view(user)

    def login_record(self, username: str):
        with self.db() as conn:
            row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            return dict(row) if row else None

    @staticmethod
    def clear_recovery(conn):
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 20:
            conn.execute("DELETE FROM account_recovery")

    def change_password(self, identity, expected_hash, encoded):
        with self.db(write=True) as conn:
            result = conn.execute(
                """UPDATE users SET password_hash=?,must_change_password=0
                WHERE id=? AND enabled=1 AND password_hash=? AND EXISTS(
                  SELECT 1 FROM devices d JOIN web_sessions s ON s.device_id=d.id AND s.user_id=d.user_id
                  WHERE d.user_id=users.id AND d.id=? AND d.revoked_at IS NULL AND s.expires_at>? AND s.issued_at=?)""",
                (encoded, identity.user_id, expected_hash, identity.device_id, time(), identity.issued_at),
            )
            if not result.rowcount:
                raise PermissionError("Web authorization changed")
            revoke_user_devices(conn, identity.user_id)
            self.audit_event(conn, identity, "password.change", "success")

    def list_users(self):
        with self.db() as conn:
            return [
                self.user_view(row)
                for row in conn.execute("SELECT * FROM users ORDER BY username LIMIT 1000")
            ]

    @staticmethod
    def require_other_ready_admin(conn, user_id):
        if not conn.execute(
            """SELECT 1 FROM users WHERE id!=? AND enabled=1
            AND platform_role='admin' AND must_change_password=0 LIMIT 1""",
            (user_id,),
        ).fetchone():
            raise ValueError("至少保留一名已完成密码设置的启用管理员。")

    def set_enabled(self, ident: str, enabled: bool, actor: CentralIdentity | None = None):
        with self.db(write=True) as conn:
            if actor is not None:
                self.require_admin(conn, actor)
            row = conn.execute("SELECT * FROM users WHERE id=?", (ident,)).fetchone()
            if not row:
                raise KeyError(ident)
            if enabled and row["departed_at"] is not None:
                raise ValueError("离职账号已关闭。")
            if bool(row["enabled"]) == enabled:
                return self.user_view(row)
            if not enabled and row["platform_role"] == "admin":
                self.require_other_ready_admin(conn, ident)
            conn.execute("UPDATE users SET enabled=? WHERE id=?", (int(enabled), ident))
            self.audit_event(conn, actor, "user.enabled" if enabled else "user.disabled", "success", ident)
            if not enabled:
                revoke_user_devices(conn, ident)
            return self.user_view(conn.execute("SELECT * FROM users WHERE id=?", (ident,)).fetchone())

    def issue(
        self,
        user_id: str,
        expected_hash: str,
        digest: str,
        expires_at: float,
        *,
        upgraded_hash=None,
        browser: tuple[str, str] | None = None,
    ):
        now, device = time(), str(uuid4())
        with self.db(write=True) as conn:
            user = conn.execute("SELECT password_hash,enabled FROM users WHERE id=?", (user_id,)).fetchone()
            if not user or not user["enabled"] or user["password_hash"] != expected_hash:
                raise ValueError("User identity changed.")
            conn.execute("DELETE FROM web_sessions WHERE expires_at<=?", (now,))
            if browser is not None:
                from .browser_login import claim_browser

                claim_browser(conn, *browser, device, now)
            if upgraded_hash:
                conn.execute("UPDATE users SET password_hash=? WHERE id=?", (upgraded_hash, user_id))
            conn.execute("INSERT INTO devices(id,user_id,created_at) VALUES (?,?,?)", (device, user_id, now))
            conn.execute(
                "INSERT INTO web_sessions VALUES (?,?,?,?,?)", (digest, user_id, device, now, expires_at)
            )
            # Retain bounded non-active records. Active devices cannot be removed here.
            conn.execute(
                """DELETE FROM devices WHERE user_id=? AND id NOT IN (
                SELECT device_id FROM web_sessions WHERE user_id=?
                ) AND created_at<?""",
                (user_id, user_id, now - 30 * 86400),
            )
        return device

    def identity(self, digest: str) -> CentralIdentity | None:
        with self.db() as conn:
            sql = """SELECT u.id,u.username,u.platform_role,w.id AS workspace_id,d.id AS device_id,
                          s.issued_at,{} AS must_change_password,{} AS last_seen
                FROM web_sessions s JOIN devices d ON d.id=s.device_id AND d.user_id=s.user_id
                JOIN users u ON u.id=s.user_id JOIN workspaces w ON w.owner_id=u.id
                JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id
                WHERE s.digest=? AND s.expires_at>? AND d.revoked_at IS NULL AND u.enabled=1"""
            params = (digest, time())
            try:
                row = conn.execute(
                    sql.format("u.must_change_password", "COALESCE(d.last_seen,d.created_at)"), params
                ).fetchone()
            except sqlite3.OperationalError as exc:
                if str(exc) not in {"no such column: u.must_change_password", "no such column: d.last_seen"}:
                    raise
                # Repository reads also support pre-upgrade fixtures and maintenance databases.
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version >= 17:
                    raise
                password_change = "u.must_change_password" if version >= 7 else "0"
                row = conn.execute(sql.format(password_change, "NULL"), params).fetchone()
        if not row:
            return None
        seen = row["last_seen"]
        if seen is not None and seen < time() - 300:
            with self.db(write=True) as conn:
                conn.execute(
                    "UPDATE devices SET last_seen=? WHERE id=? AND revoked_at IS NULL AND COALESCE(last_seen,created_at)=?",
                    (time(), row["device_id"], seen),
                )
        return CentralIdentity(*tuple(row)[:6], must_change_password=bool(row["must_change_password"]))

    def active_device(self, user_id: str, device_id: str) -> bool:
        with self.db() as conn:
            return (
                conn.execute(
                    """SELECT 1 FROM web_sessions s JOIN devices d ON d.id=s.device_id AND d.user_id=s.user_id
                JOIN users u ON u.id=s.user_id JOIN workspaces w ON w.owner_id=u.id
                JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id
                WHERE s.user_id=? AND s.device_id=? AND s.expires_at>? AND d.revoked_at IS NULL
                AND u.enabled=1 AND u.must_change_password=0""",
                    (user_id, device_id, time()),
                ).fetchone()
                is not None
            )

    def revoke(self, user_id: str, device_id: str):
        with self.db(write=True) as conn:
            self._revoke_device(conn, user_id, device_id)

    @staticmethod
    def _revoke_device(conn, user_id: str, device_id: str):
        result = conn.execute(
            "UPDATE devices SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at IS NULL",
            (time(), device_id, user_id),
        )
        if not result.rowcount:
            raise KeyError(device_id)
        conn.execute("DELETE FROM web_sessions WHERE device_id=? AND user_id=?", (device_id, user_id))

    def workspace(self, identity: CentralIdentity):
        with self.db() as conn:
            row = conn.execute(
                """SELECT w.id,w.label FROM workspaces w JOIN memberships m ON m.workspace_id=w.id
                WHERE w.id=? AND m.user_id=?""",
                (identity.workspace_id, identity.user_id),
            ).fetchone()
            if not row:
                raise KeyError(identity.workspace_id)
            return dict(row)

    def targets(self, identity: CentralIdentity, ident: str | None = None):
        # Platform role is deliberately absent from this query. Target grants
        # and membership must both match the server-authenticated identity.
        with self.db() as conn:
            claim = (
                " AND EXISTS(SELECT 1 FROM socket_claims c WHERE c.binding_id=b.id)"
                if has_policy(conn)
                else ""
            )
            sql = f"""SELECT t.id,t.label,t.kind,t.status,t.config_revision AS configRevision,g.role,
                     (SELECT error_code FROM connection_attempts a WHERE a.target_id=t.id
                      ORDER BY a.created_at DESC,a.rowid DESC LIMIT 1) AS lastErrorCode,
                     (SELECT MAX(verified_at) FROM connection_attempts a WHERE a.target_id=t.id) AS lastVerifiedAt,
                     EXISTS(SELECT 1 FROM approved_bindings b WHERE b.target_id=t.id AND b.user_id=g.user_id
                     AND b.workspace_id=t.workspace_id AND b.enabled=1 AND t.status!='disabled' AND g.role='owner'{claim}) AS manageable
                     FROM targets t
                     JOIN target_grants g ON g.target_id=t.id AND g.workspace_id=t.workspace_id
                     JOIN memberships m ON m.workspace_id=t.workspace_id AND m.user_id=g.user_id
                     JOIN users u ON u.id=g.user_id
                     WHERE t.workspace_id=? AND g.user_id=? AND u.enabled=1 AND t.kind='ssh'"""
            params = [identity.workspace_id, identity.user_id]
            if ident is not None:
                sql += " AND t.id=?"
                params.append(ident)
            rows = [
                dict(row)
                for row in conn.execute(sql + " ORDER BY t.label,t.id LIMIT ?", [*params, MAX_SSH_TARGETS])
            ]
            if ident is not None and not rows:
                raise KeyError(ident)
            return rows

    def add_placeholder(self, user_id: str, label: str, kind="ssh"):
        """Internal SSH metadata fixture/bootstrap helper; does not bind any connection."""
        if kind != "ssh":
            raise ValueError("Only SSH targets are supported.")
        ident = str(uuid4())
        with self.db(write=True) as conn:
            row = conn.execute("SELECT id FROM workspaces WHERE owner_id=?", (user_id,)).fetchone()
            if not row:
                raise KeyError(user_id)
            workspace = row["id"]
            conn.execute(
                "INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES (?,?,?,?,'unconfigured',?)",
                (ident, workspace, label, kind, time()),
            )
            conn.execute("INSERT INTO target_grants VALUES (?,?,?,'owner')", (workspace, ident, user_id))
        return ident

    def audit(self, identity: CentralIdentity | None, action: str, outcome: str, object_id=None):
        with self.db(write=True) as conn:
            self.audit_event(conn, identity, action, outcome, object_id)

    @staticmethod
    def audit_event(conn, identity, action, outcome, object_id=None, *, operation=None):
        conn.execute(
            "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at) VALUES (?,?,?,?,?,?)",
            (
                identity.user_id if identity else None,
                identity.device_id if identity else None,
                action,
                object_id,
                outcome,
                time(),
            ),
        )
        if operation is not None:
            conn.execute("UPDATE audit SET operation_id=? WHERE id=last_insert_rowid()", (operation,))
