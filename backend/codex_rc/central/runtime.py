"""One pinned transport per owner-bound, authorized Codex environment."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from time import monotonic, time
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

from ..domain import Conflict
from ..rpc import AppServer, RpcError
from ..session_scan import InvalidNativeResponse, catalog_page
from ..sessions import SessionManager
from ..usage import Usage
from ..history_search import HistorySearch
from ..transport import TransportFailure
from .connection_attempts import MANUAL_DISCONNECT, VERIFIED_TRANSPORT_LOST, latest_attempt
from .registry import SavedCredentialsUnavailable, SavedRestore, TargetRegistry
from .vault import CredentialVault, PreparedPassword, VaultUnavailable, read_vault_key
from .repository import CentralIdentity
from .ssh_connector import ApprovedSSHBinding, SSHAppServerTransport
from .ssh_credentials import temporary_credential
from .schemas import PrivateKeyConnect


class ConnectionLimit(Exception):
    pass


RECOVERY_OFFSETS = (3.0, 5.0, 15.0, 30.0, 60.0)
RECOVERY_STABLE_SECONDS = 30.0
RECOVERY_OPERATION_PREFIX = "recovery-"
SCAN_INTERVAL = 5
SCAN_BACKOFF = (1, 2, 5, 10, 20)
log = logging.getLogger(__name__)


class ConnectionPhase(Enum):
    OFFLINE = "offline"
    MANUALLY_DISCONNECTED = "manually_disconnected"
    VERIFYING = "verifying"
    WAITING_TO_RECOVER = "waiting_to_recover"
    ONLINE = "online"
    FAILED = "failed"

    @property
    def public_state(self):
        if self in (ConnectionPhase.VERIFYING, ConnectionPhase.WAITING_TO_RECOVER):
            return "connecting"
        if self is ConnectionPhase.MANUALLY_DISCONNECTED:
            return "offline"
        return self.value


@dataclass(frozen=True)
class RecoveryAttempt:
    owner: CentralIdentity
    task: asyncio.Task


@dataclass(frozen=True)
class RecoveryPlan:
    binding: ApprovedSSHBinding
    password_revision: str | None
    key_revision: int | None
    deadlines: tuple[float, ...]


@dataclass
class ActiveConnection:
    owner: CentralIdentity
    target: str
    operation: str
    manager: SessionManager
    rpc: AppServer
    usage: Usage = field(init=False)
    search: HistorySearch = field(init=False)
    key_revision: int | None = None
    candidate_id: str | None = None
    online: bool = False
    task: asyncio.Task | None = None
    scan_task: asyncio.Task | None = None
    password_save: PreparedPassword | None = None
    password_revision: str | None = None
    windows: bool = False
    recovery: RecoveryPlan | None = None
    verified_since: float = 0.0

    def __post_init__(self):
        self.usage = Usage(self.manager)
        self.search = HistorySearch(self.manager)


class TargetConnections:
    def __init__(self, registry: TargetRegistry, transport_factory=SSHAppServerTransport):
        self.registry = registry
        self.transport_factory = transport_factory
        self.active: dict[str, ActiveConnection] = {}
        self.observations = Counter()
        # At most one delayed recovery per target, tied to its latest attempt.
        self.recovering: dict[str, RecoveryAttempt] = {}
        self.closing = False
        self.enrolling: dict[tuple[str, str], tuple[str, asyncio.Task]] = {}
        self.enrollment_attempts: list[tuple[float, str, str]] = []
        self.key_attempts: list[tuple[float, str]] = []
        self.key_workers = asyncio.Semaphore(2)
        self.on_interaction_resolved = lambda target, operation: None
        self.on_connection_lost = lambda target: None
        self.interaction_claims = None
        self.on_thread_deleted = lambda target, ident: None

    async def supplied_credential(self, owner, body):
        if not isinstance(body, PrivateKeyConnect):
            return temporary_credential(body)
        now = monotonic()
        self.key_attempts = [entry for entry in self.key_attempts if entry[0] > now - 300]
        if len(self.key_attempts) >= 64 or sum(user == owner.user_id for _, user in self.key_attempts) >= 8:
            raise ConnectionLimit()
        self.key_attempts.append((now, owner.user_id))
        async with self.key_workers:
            with self.registry.repo.db() as db:
                self.registry.require_active(db, owner, recent=True)
            return await asyncio.to_thread(temporary_credential, body)

    def status(self, owner, target):
        with self.registry.repo.db() as db:
            self.registry.require_active(db, owner)
            binding = self.registry.view(self.registry.owned_ssh(db, owner, target))
            row = latest_attempt(db, target)
            verified = db.execute(
                "SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?", (target,)
            ).fetchone()[0]
        error = row["error_code"] if row else None
        phase = self.connection_phase(owner, target, error)
        return dict(
            binding=binding,
            targetId=target,
            state=phase.public_state,
            operationId=row["operation_id"] if row else None,
            lastVerifiedAt=verified,
            errorCode=None if error == MANUAL_DISCONNECT else error,
        )

    def connection_phase(self, owner, target, error):
        if error == MANUAL_DISCONNECT:
            return ConnectionPhase.MANUALLY_DISCONNECTED
        scope = (owner.user_id, owner.workspace_id)
        entry = self.active.get(target)
        if (
            entry
            and (entry.owner.user_id, entry.owner.workspace_id) == scope
            and entry.task
            and not entry.task.done()
            and not entry.task.cancelling()
        ):
            if entry.online and not entry.rpc.closed.is_set() and entry.manager.synchronized:
                return ConnectionPhase.ONLINE
            if not entry.online and not error:
                return ConnectionPhase.VERIFYING
        recovery = self.recovering.get(target)
        if (
            recovery
            and (recovery.owner.user_id, recovery.owner.workspace_id) == scope
            and not recovery.task.done()
            and not recovery.task.cancelling()
        ):
            return ConnectionPhase.WAITING_TO_RECOVER
        return ConnectionPhase.FAILED if error else ConnectionPhase.OFFLINE

    def target_views(self, owner, target=None):
        rows = self.registry.repo.targets(owner, target)
        if target is not None and not rows:
            raise KeyError("Target unavailable")
        for row in rows:
            error = row.pop("lastErrorCode", None)
            row["connectionState"] = (
                self.connection_phase(owner, row["id"], error).public_state
                if row["manageable"]
                else "offline"
            )
            if not row["manageable"]:
                row["lastVerifiedAt"] = None
        return rows

    def _at_capacity(self, owner):
        return (
            len(self.active) + len(self.enrolling) >= 32
            or sum(entry.owner.user_id == owner.user_id for entry in self.active.values())
            + sum(user == owner.user_id for user, _ in self.enrolling.values())
            >= 4
        )

    def restore_after_login(self, owner, directory: Path, *, saved_restore=False):
        """One bounded pass after authentication or an owner-bound workspace subscription.

        Only existing, previously verified owner bindings can be restored. The
        regular transport startup rechecks the current device, target, pin and
        credential generation, and its asynchronous verification remains the
        authority for publishing the target's catalog.
        """
        repo = self.registry.repo
        try:
            with repo.db() as db:
                self.registry.require_active(db, owner, recent=not saved_restore)
            targets = self.target_views(owner)
        except (PermissionError, KeyError, Conflict, sqlite3.Error):
            return
        for row in targets:
            target = row["id"]
            verified = row["lastVerifiedAt"]
            if (
                not row["manageable"]
                or verified is None
                or target in self.active
                or target in self.recovering
            ):
                continue
            # Keep login work bounded by the same capacity as interactive
            # connections; never displace an existing transport.
            if self._at_capacity(owner):
                break
            self.restore_target(owner, target, directory)

    def saved_restore_revisions(self, db, owner, target, *, mode: SavedRestore):
        verified = self.registry.require_saved_restore(db, owner, target, mode=mode)
        saved = CredentialVault.password_info(db, target)
        if saved and saved["updatedAt"] <= verified:
            return saved["revision"], None
        key = db.execute(
            """SELECT revision FROM target_credentials
            WHERE target_id=? AND kind='dedicated' AND updated_at<=?""",
            (target, verified),
        ).fetchone()
        return None, key["revision"] if key else None

    def restore_target(self, owner, target, directory):
        """One authorized attempt; never retain credentials for a retry."""
        if self.closing or target in self.active:
            return
        try:
            self.start_saved(owner, target, directory, str(uuid4()), "automatic")
        except (Conflict, ConnectionLimit, KeyError, PermissionError, sqlite3.Error):
            return

    def start_saved(
        self, owner, target, directory, operation, mode: SavedRestore, *, recovery=None, recovery_after=None
    ):
        with self.registry.repo.db() as db:
            password_revision, key_revision = self.saved_restore_revisions(db, owner, target, mode=mode)
        if recovery and (password_revision, key_revision) != (
            recovery.password_revision,
            recovery.key_revision,
        ):
            raise Conflict("已保存 SSH 凭据已变化，请刷新。")
        if not password_revision and not key_revision:
            raise SavedCredentialsUnavailable("请在详情中验证并保存此连接的 SSH 凭据。")
        try:
            vault = CredentialVault(self.registry, read_vault_key(directory))
            if password_revision:
                credential = vault.load_password(owner, target, password_revision, saved_restore=mode)
            else:
                credential = vault.load_for_connection(owner, target, key_revision, saved_restore=mode)
        except VaultUnavailable:
            raise SavedCredentialsUnavailable("保存的 SSH 凭据不可用，请在详情中检查。") from None
        self.start(
            owner,
            target,
            operation,
            credential,
            key_revision=key_revision,
            password_revision=password_revision,
            saved_restore=mode,
            recovery=recovery,
            recovery_after=recovery_after,
        )

    def _new_session(self, binding, credential, *, authorize_start=None):
        transport = self.transport_factory(binding, credential, authorize_start=authorize_start)
        # The connection manager owns the SSH lifetime. Its native session
        # manager handles account-scoped catalog, events and transcript data.
        manager = SessionManager(transport_factory=lambda: transport, reconnect=False)
        rpc = AppServer(transport, manager.event)
        manager.rpc = rpc
        return manager, rpc

    def _publish_connection(self, entry: ActiveConnection):
        target, manager = entry.target, entry.manager
        manager.observations = self.observations

        def resolved(operation_id):
            if (
                self.active.get(target) is entry
                and entry.online
                and manager.synchronized
                and not entry.rpc.closed.is_set()
            ):
                self.on_interaction_resolved(target, operation_id)

        manager.on_resolved = resolved
        manager.on_disconnect = lambda: self.on_connection_lost(target)
        manager.on_thread_deleted = lambda ident: self.on_thread_deleted(target, ident)
        if entry.online:
            manager.connected = manager.synchronized = True
        self.active[target] = entry
        entry.task = asyncio.create_task(self._serve(entry, already_verified=entry.online))

    def start(
        self,
        owner,
        target,
        operation,
        credential,
        key_revision=None,
        candidate_id=None,
        *,
        password_save=None,
        password_revision=None,
        saved_restore: SavedRestore | None = None,
        recovery=None,
        recovery_after=None,
    ):
        if self.closing:
            raise Conflict("运行环境服务正在停止。")
        if saved_restore and (candidate_id or password_save or not (password_revision or key_revision)):
            raise PermissionError("Only existing saved credentials may be restored")
        if saved_restore == "recovery" and (recovery is None or recovery_after is None):
            raise PermissionError("Recovery requires a prior verified connection")
        binding = self.registry.resolve(owner, target, saved_restore=saved_restore)
        if recovery and binding != recovery.binding:
            raise Conflict("运行环境连接已变化。")
        with self.registry.repo.db(write=True) as db:
            if saved_restore:
                self.registry.require_saved_restore(db, owner, target, mode=saved_restore)
                if recovery_after and not self.is_latest_failure(db, target, *recovery_after):
                    raise Conflict("运行环境连接已变化。")
            else:
                self.registry.require_active(db, owner, recent=True)
            self.registry.owned(db, owner, target)
            if password_revision:
                saved = CredentialVault.password_info(db, target)
                if not saved or saved["revision"] != password_revision:
                    raise Conflict("已保存 SSH 密码已变化，请刷新。")
            if db.execute(
                "SELECT 1 FROM connection_attempts WHERE target_id=? AND operation_id=?", (target, operation)
            ).fetchone():
                return
            if entry := self.active.get(target):
                if candidate_id != entry.candidate_id:
                    raise Conflict("请先断开当前环境连接，再验证新密钥。")
                return
            if self._at_capacity(owner):
                raise ConnectionLimit()
            # Recovery IDs are server-generated; Web connect operations are UUIDs.
            # Keep the existing user-initiated budget independent of recovery.
            recovering = saved_restore == "recovery"
            limit = len(RECOVERY_OFFSETS) if recovering else 4
            attempts = db.execute(
                """SELECT COUNT(*) FROM connection_attempts WHERE target_id=? AND created_at>?
                AND error_code IS NOT ? AND (operation_id GLOB ?) = ?""",
                (target, time() - 300, MANUAL_DISCONNECT, RECOVERY_OPERATION_PREFIX + "*", int(recovering)),
            ).fetchone()[0]
            if attempts >= limit:
                raise ConnectionLimit()
            db.execute(
                "INSERT INTO connection_attempts(target_id,operation_id,created_at) VALUES (?,?,?)",
                (target, operation, time()),
            )
            # Keep the last successful verification plus one day of replay protection.
            db.execute(
                """DELETE FROM connection_attempts WHERE target_id=? AND created_at<? AND
                (verified_at IS NULL OR verified_at < (SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?))""",
                (target, time() - 86400, target),
            )

        def authorize_start():
            if self.closing or self.active.get(target) is not entry:
                raise PermissionError("Connection no longer active")
            self.permitted(entry)
            try:
                current = self.registry.resolve(owner, target, saved_restore=saved_restore)
            except Conflict:
                raise PermissionError("Binding changed") from None
            if current != binding:
                raise PermissionError("Binding changed")

        # A daemon may be replacing its own socket. Wait for it instead of
        # launching another daemon during transport recovery.
        manager, rpc = self._new_session(
            binding, credential, authorize_start=None if recovery else authorize_start
        )
        entry = ActiveConnection(
            owner,
            target,
            operation,
            manager,
            rpc,
            key_revision=key_revision,
            candidate_id=candidate_id,
            password_save=password_save,
            password_revision=password_revision,
            windows=binding.windows,
            recovery=recovery,
        )
        self._publish_connection(entry)
        pending = self.recovering.pop(target, None)
        if pending and pending.task is not asyncio.current_task():
            pending.task.cancel()

    async def enroll(self, owner, binding, label, credential, operation, *, remember=None):
        """Verify a deployment-pinned, fixed socket, before persisting its owner binding."""
        socket_id = self.registry.check_enrollment(owner, binding)
        host = self.registry.canonical_key(binding)
        reservation = ("inventory", socket_id) if socket_id else (host, binding.socket_path)
        now = monotonic()
        self.enrollment_attempts = [x for x in self.enrollment_attempts if x[0] > now - 300]
        if (
            reservation in self.enrolling
            or self._at_capacity(owner)
            or sum(user == owner.user_id for _, user, _ in self.enrollment_attempts) >= 4
            or sum(key == host for _, _, key in self.enrollment_attempts) >= 12
            or len(self.enrollment_attempts) >= 120
        ):
            raise ConnectionLimit()
        self.enrollment_attempts.append((now, owner.user_id, host))
        task = asyncio.current_task()
        self.enrolling[reservation] = (owner.user_id, task)
        rpc = None
        published = False
        try:
            manager, rpc = self._new_session(
                self.registry.transport_binding(binding),
                credential,
                authorize_start=lambda: self.registry.check_enrollment(owner, binding),
            )
            async with asyncio.timeout(25):
                await self.verify_catalog(
                    rpc, manager, lambda: self.registry.check_enrollment(owner, binding)
                )
            if rpc.closed.is_set():
                raise TransportFailure("codex_verification", retryable=False)
            target = self.registry.enroll_verified(owner, label, binding, operation, remember=remember)
            entry = ActiveConnection(
                owner,
                target,
                operation,
                manager,
                rpc,
                online=True,
                windows=binding.windows,
            )
            self._publish_connection(entry)
            published = True
            return target
        except asyncio.CancelledError:
            if not self.registry.repo.active_device(owner.user_id, owner.device_id):
                raise PermissionError("Web authorization changed") from None
            raise
        finally:
            self.enrolling.pop(reservation, None)
            if not published and rpc:
                await rpc.close()

    @staticmethod
    async def verify_catalog(rpc, manager, check):
        try:
            async with asyncio.timeout(20):
                await rpc.connect()
        except TransportFailure:
            raise
        except TimeoutError:
            raise TransportFailure("codex_initialize_timeout", retryable=False) from None
        except (ConnectionClosed, ConnectionResetError):
            raise TransportFailure("codex_initialize_failed", retryable=True) from None
        except (RpcError, OSError):
            raise TransportFailure("codex_initialize_failed", retryable=False) from None
        # The shared daemon may announce its current account just after initialize.
        # Never publish a catalog from an invalidated epoch, but allow bounded
        # read-only verification of the new epoch on the same authenticated socket.
        for _ in range(3):
            check()
            epoch = manager.epoch
            params = manager.saved_params()
            params.update(limit=1, useStateDbOnly=True)
            try:
                page = await rpc.call("thread/list", params, timeout=7)
            except TimeoutError:
                raise TransportFailure("codex_catalog_timeout", retryable=False) from None
            except RpcError:
                raise TransportFailure("codex_catalog_rejected", retryable=False) from None
            except (ConnectionClosed, ConnectionResetError):
                raise TransportFailure(VERIFIED_TRANSPORT_LOST, retryable=True) from None
            except OSError:
                raise TransportFailure(VERIFIED_TRANSPORT_LOST, retryable=False) from None
            try:
                catalog_page(page)
            except InvalidNativeResponse:
                raise TransportFailure("codex_catalog_rejected", retryable=False) from None
            if rpc.closed.is_set():
                raise TransportFailure(VERIFIED_TRANSPORT_LOST, retryable=True)
            if epoch == manager.epoch:
                return
        raise TransportFailure("codex_account_changed", retryable=False)

    def permitted(self, entry):
        with self.registry.repo.db() as db:
            self.registry.owned(db, entry.owner, entry.target)
            if not entry.online:
                self.registry.require_active(db, entry.owner)
                if entry.password_revision:
                    saved = CredentialVault.password_info(db, entry.target)
                    if not saved or saved["revision"] != entry.password_revision:
                        raise PermissionError("Saved SSH password changed")
            else:
                # Another device belonging to this owner can keep using the environment.
                if self.active_owner(db, entry.owner) is None:
                    raise PermissionError()
            if entry.candidate_id:
                valid = db.execute(
                    """SELECT 1 FROM candidate_credentials c JOIN target_credentials a
                    ON c.target_id=a.target_id AND a.revision=c.revision-1
                    WHERE c.target_id=? AND c.id=? AND c.revision=?""",
                    (entry.target, entry.candidate_id, entry.key_revision),
                ).fetchone()
                if not valid:
                    raise PermissionError()
            elif (
                entry.key_revision is not None
                and not db.execute(
                    "SELECT 1 FROM target_credentials WHERE target_id=? AND revision=? AND kind='dedicated'",
                    (entry.target, entry.key_revision),
                ).fetchone()
            ):
                raise PermissionError()

    @staticmethod
    def active_owner(db, previous):
        """Select a currently valid device of the SAME owner/workspace.

        Only used internally to maintain an already authorized target. No
        session token or credential is synthesized or exposed.
        """
        row = db.execute(
            """SELECT u.id,u.username,u.platform_role,m.workspace_id,d.id,s.issued_at
            FROM users u JOIN memberships m ON m.user_id=u.id
            JOIN web_sessions s ON s.user_id=u.id
            JOIN devices d ON d.id=s.device_id AND d.user_id=u.id
            WHERE u.id=? AND m.workspace_id=? AND u.enabled=1 AND u.must_change_password=0
            AND d.revoked_at IS NULL AND s.expires_at>?
            ORDER BY (d.id=?) DESC,s.issued_at DESC LIMIT 1""",
            (previous.user_id, previous.workspace_id, time(), previous.device_id),
        ).fetchone()
        return CentralIdentity(*row) if row else None

    def schedule_recovery(self, entry, error, plan, lost_at):
        if self.closing or entry.target in self.recovering:
            return
        try:
            with self.registry.repo.db() as db:
                if not self.is_latest_failure(db, entry.target, entry.operation, error):
                    return
                owner = self.active_owner(db, entry.owner)
                if owner is None:
                    return
                if plan is None:
                    password, key = self.saved_restore_revisions(db, owner, entry.target, mode="automatic")
                    if not password and not key:
                        return
            if plan is None:
                binding = self.registry.resolve(owner, entry.target, saved_restore="automatic")
                plan = RecoveryPlan(
                    binding, password, key, tuple(lost_at + offset for offset in RECOVERY_OFFSETS)
                )
        except (Conflict, PermissionError, KeyError, sqlite3.Error):
            return
        if not plan.deadlines:
            return
        task = asyncio.create_task(self.recover_verified_loss(entry, error, plan))
        self.recovering[entry.target] = RecoveryAttempt(entry.owner, task)
        log.debug("Scheduled recovery of a previously verified SSH connection")

    @staticmethod
    def is_latest_failure(db, target, operation, error):
        row = latest_attempt(db, target)
        return row is not None and row["operation_id"] == operation and row["error_code"] == error

    async def recover_verified_loss(self, entry, error, plan):
        target = entry.target
        deadline, *remaining = plan.deadlines
        try:
            await asyncio.sleep(max(0, deadline - monotonic()))
            if self.closing or target in self.active:
                return
            with self.registry.repo.db() as db:
                if not self.is_latest_failure(db, target, entry.operation, error):
                    return
                owner = self.active_owner(db, entry.owner)
            if owner:
                self.start_saved(
                    owner,
                    target,
                    self.registry.repo.path.parent,
                    f"{RECOVERY_OPERATION_PREFIX}{uuid4()}",
                    "recovery",
                    recovery=replace(plan, deadlines=tuple(remaining)),
                    recovery_after=(entry.operation, error),
                )
        except (Conflict, ConnectionLimit, PermissionError, KeyError, sqlite3.Error):
            return
        finally:
            record = self.recovering.get(target)
            if record and record.task is asyncio.current_task():
                self.recovering.pop(target, None)

    async def _verify(self, entry):
        self.permitted(entry)
        async with asyncio.timeout(25):
            await self.verify_catalog(entry.rpc, entry.manager, lambda: self.permitted(entry))
        self.permitted(entry)
        with self.registry.repo.db(write=True) as db:
            self.registry.require_active(db, entry.owner)
            self.registry.owned(db, entry.owner, entry.target)
            if entry.candidate_id:
                CredentialVault.promote(db, entry.target, entry.candidate_id, entry.key_revision)
            if entry.password_save:
                CredentialVault.commit_password(db, entry.owner, entry.target, entry.password_save)
            db.execute(
                "UPDATE connection_attempts SET verified_at=? WHERE target_id=? AND operation_id=?",
                (time(), entry.target, entry.operation),
            )
        entry.password_save = None
        entry.password_revision = None
        if entry.candidate_id:
            entry.candidate_id = None
            self.registry.repo.audit(entry.owner, "credential.rotate", "success", entry.target)
        entry.online = entry.manager.connected = entry.manager.synchronized = True
        entry.verified_since = monotonic()

    async def _serve(self, entry, *, already_verified=False):
        verification = None if already_verified else asyncio.create_task(self._verify(entry))
        closed = None
        error = None
        epoch = entry.manager.epoch
        retryable = False
        plan = entry.recovery
        try:
            if verification:
                while not verification.done():
                    await asyncio.wait({verification}, timeout=1)
                    self.permitted(entry)
                await verification
            self.registry.repo.audit(entry.owner, "target.connect", "success", entry.target)
            closed = asyncio.create_task(entry.rpc.closed.wait())
            # A healthy SSH connection belongs to the authorized target, not
            # a browser tab or a recent HTTP read. Only health, grants and an
            # actual valid owner session govern its lifetime.
            while not entry.rpc.closed.is_set() and entry.manager.synchronized:
                self.permitted(entry)
                # Keep heartbeat timeouts distinct from an explicit stop of entry.task.
                await asyncio.wait({closed}, timeout=1)
            if not entry.manager.synchronized:
                error = "codex_account_changed"
            elif entry.rpc.closed.is_set():
                error = VERIFIED_TRANSPORT_LOST
                retryable = True
                if plan and monotonic() - entry.verified_since >= RECOVERY_STABLE_SECONDS:
                    plan = None
                if plan and not plan.deadlines:
                    error = "codex_recovery_exhausted"
                    retryable = False
        except asyncio.CancelledError:
            raise
        except (KeyError, PermissionError):
            error = "authorization_changed"
        except TransportFailure as exc:
            error = exc.code
            retryable = exc.retryable and entry.manager.epoch == epoch
        except Exception:
            error = "codex_verification"
        finally:
            lost_at = monotonic()
            recover = retryable and (entry.online or (plan and plan.deadlines))
            if closed:
                closed.cancel()
                await asyncio.gather(closed, return_exceptions=True)
            if verification:
                verification.cancel()
                await asyncio.gather(verification, return_exceptions=True)
            cleaned = False
            try:
                entry.online = entry.manager.connected = entry.manager.synchronized = False
                if entry.scan_task:
                    entry.scan_task.cancel()
                    await asyncio.gather(entry.scan_task, return_exceptions=True)
                    entry.scan_task = None
                entry.manager.reset_scan()
                try:
                    entry.manager.on_disconnect()
                finally:
                    await entry.rpc.close()
                if error:
                    with self.registry.repo.db(write=True) as db:
                        db.execute(
                            "UPDATE connection_attempts SET error_code=? WHERE target_id=? AND operation_id=?",
                            (error, entry.target, entry.operation),
                        )
                    self.registry.repo.audit(entry.owner, "target.connect", error, entry.target)
                cleaned = True
            finally:
                if self.active.get(entry.target) is entry:
                    self.active.pop(entry.target, None)
                    if recover and cleaned and entry.task and not entry.task.cancelling():
                        self.schedule_recovery(entry, error, plan, lost_at)

    def scan_diagnostics(self, owner, target):
        """Read-only, authorized health for a single active connection generation."""
        try:
            entry = self.reader(owner, target)
        except (PermissionError, KeyError, Conflict):
            return None
        return entry.manager.scan_health.view(entry.manager.epoch)

    async def scan_loaded(self, entry, epoch, subscribed):
        """One scan. Check access inside the manager lock and before native attachment."""
        manager = entry.manager

        def verify():
            if (
                self.closing
                or self.active.get(entry.target) is not entry
                or not entry.online
                or not entry.task
                or entry.task.done()
                or entry.task.cancelling()
                or entry.rpc.closed.is_set()
                or not manager.synchronized
                or epoch != manager.epoch
                or not subscribed()
            ):
                raise PermissionError()
            try:
                self.permitted(entry)
            except KeyError:
                raise PermissionError() from None

        await manager.scan(verify=verify)

    async def supervise_scans(self, entry, subscribed):
        """Apply the same retry budget to partial reads and unexpected task exits."""
        manager = entry.manager
        epoch = manager.epoch
        health = manager.scan_health
        try:
            while not health.degraded and manager.epoch == epoch:
                if health.failures > len(SCAN_BACKOFF):
                    health.degraded = True
                    manager.catalog_changed()
                    return
                if health.failures:
                    # Native notifications cannot bypass retry backoff. A manual
                    # scan uses the same lock and can restore normal operation.
                    delay = max(0, health.failed_at + SCAN_BACKOFF[health.failures - 1] - monotonic())
                    health.retry_at = time() + delay
                    await asyncio.sleep(delay)
                    health.retry_at = None
                manager.scan_wakeup.clear()
                failures = health.failures
                try:
                    await self.scan_loaded(entry, epoch, subscribed)
                except PermissionError:
                    return
                except (Conflict, RpcError, TimeoutError, ConnectionError):
                    if not entry.online or manager.epoch != epoch:
                        return
                    if failures == health.failures:
                        manager.scan_failed("internal")
                if not health.failures:
                    try:
                        async with asyncio.timeout(SCAN_INTERVAL):
                            await manager.scan_wakeup.wait()
                    except TimeoutError:
                        pass
        finally:
            health.retry_at = None

    async def disconnect(self, owner, target):
        repo = self.registry.repo
        with repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned_ssh(db, owner, target)
            latest = latest_attempt(db, target)
            if not latest or latest["error_code"] != MANUAL_DISCONNECT:
                db.execute(
                    "INSERT INTO connection_attempts(target_id,operation_id,created_at,error_code) VALUES (?,?,?,?)",
                    (target, str(uuid4()), time(), MANUAL_DISCONNECT),
                )
        await self.stop(target)
        repo.audit(owner, "target.disconnect", "success", target)
        return self.status(owner, target)

    async def stop(self, target):
        recovery = self.recovering.pop(target, None)
        entry = self.active.get(target)
        await self._stop_connections([entry] if entry else [], [recovery.task] if recovery else [])

    async def _stop_connections(self, entries, pending):
        tasks = pending + [entry.task for entry in entries if entry.task]
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for entry in entries:
            # A just-created task may have been cancelled before its first line.
            if self.active.get(entry.target) is entry:
                entry.manager.reset_scan()
                await entry.rpc.close()
                if self.active.get(entry.target) is entry:
                    self.active.pop(entry.target, None)

    async def stop_user(self, user_id):
        # Capture the runtime instances before yielding: a new login can
        # establish an authorized connection while an old transport closes.
        entries = [entry for entry in self.active.values() if entry.owner.user_id == user_id]
        pending = [task for user, task in self.enrolling.values() if user == user_id]
        for target, recovery in tuple(self.recovering.items()):
            if recovery.owner.user_id == user_id:
                self.recovering.pop(target)
                pending.append(recovery.task)
        await self._stop_connections(entries, pending)

    async def close(self):
        self.closing = True
        tasks = [task for _, task in self.enrolling.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(self.stop(t) for t in set(self.active) | set(self.recovering)))

    def reader(self, owner, target):
        with self.registry.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
        entry = self.active.get(target)
        if (
            not entry
            or entry.owner.user_id != owner.user_id
            or entry.owner.workspace_id != owner.workspace_id
            or not entry.online
            or not entry.manager.synchronized
            or entry.rpc.closed.is_set()
            or not entry.task
            or entry.task.done()
            or entry.task.cancelling()
        ):
            raise Conflict("请先连接此运行环境。")
        self.permitted(entry)
        return entry
