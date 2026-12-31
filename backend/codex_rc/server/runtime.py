"""One pinned transport per owner-bound, authorized Codex environment."""

from __future__ import annotations

import asyncio
import logging
import math
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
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
from ..transport import HistoryTransportFactory, TransportFailure
from .history_channel import TargetAppServer
from .connection_attempts import MANUAL_DISCONNECT, VERIFIED_TRANSPORT_LOST, latest_attempt
from . import connection_policy, device_recovery as durable
from .connection_policy import RecoveryDecision, RecoveryPlan
from .registry import SavedCredentialsUnavailable, SavedRestore, TargetRegistry
from .vault import CredentialVault, PreparedPassword, VaultUnavailable, read_vault_key
from .repository import WebIdentity
from .ssh_connector import SSHAppServerTransport
from .ssh_credentials import temporary_credential
from .schemas import PrivateKeyConnect
from .thread_store import ThreadMemory


class ConnectionLimit(Exception):
    pass


def verification_window(now, budgets):
    # Each list contains only attempts still in the sliding five-minute window.
    blocked = [(sorted(times)[-limit] + 300, label) for label, times, limit in budgets if len(times) >= limit]
    if blocked:
        until, label = max(blocked)
        raise ConnectionLimit(f"{label}验证次数达到上限，请 {max(1, math.ceil(until - now))} 秒后重试。")


def capacity_error():
    return ConnectionLimit(
        f"服务器的 {connection_policy.MAX_CONNECTIONS} 个 SSH 连接名额已用完，请先断开闲置连接。"
    )


RECOVERY_OFFSETS = (3.0, 5.0, 15.0, 30.0, 60.0)
RECOVERY_OPERATION_PREFIX = "recovery-"
SCAN_INTERVAL = 5
SCAN_BACKOFF = (1, 2, 5, 10, 20)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecoveryAttempt:
    owner: WebIdentity
    task: asyncio.Task
    epoch: str = field(default_factory=lambda: str(uuid4()))


@dataclass
class ActiveConnection:
    owner: WebIdentity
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
    verification_done: asyncio.Event = field(default_factory=asyncio.Event, init=False)
    verified_since: float = 0.0
    automatic: bool = False
    terminal_restricted: bool = False
    thread_memory: ThreadMemory = field(default_factory=ThreadMemory, init=False, repr=False)

    def __post_init__(self):
        self.usage = Usage(self.manager)
        self.search = HistorySearch(self.manager)


class TargetConnections:
    def __init__(self, registry: TargetRegistry, transport_factory=SSHAppServerTransport):
        self.registry = registry
        self.transport_factory = transport_factory
        self.active: dict[str, ActiveConnection] = {}
        self.startup_until = monotonic() + 15
        self.startup_reads: dict[asyncio.Future, str] = {}
        self.observations = Counter()
        # At most one delayed recovery per target, tied to its latest attempt.
        self.recovering: dict[str, RecoveryAttempt] = {}
        self.closing = False
        self.enrolling: dict[tuple[str, ...], tuple[str, asyncio.Task]] = {}
        self.enrollment_attempts: list[tuple[float, str, str]] = []
        self.key_attempts: list[tuple[float, str]] = []
        self.key_workers = asyncio.Semaphore(2)
        self.on_interaction_resolved = lambda target, operation: None
        self.on_connection_lost = lambda target: None
        self.on_notice = lambda *args: None
        self.thread_cleanup = None
        self.thread_store = None

    def on_thread_deleted(self, target, ident):
        if entry := self.active.get(target):
            entry.thread_memory.discard(ident)
        if self.thread_cleanup:
            self.thread_cleanup.enqueue(target, ident)

    async def supplied_credential(self, owner, body):
        if not isinstance(body, PrivateKeyConnect):
            return temporary_credential(body)
        now = monotonic()
        self.key_attempts = [entry for entry in self.key_attempts if entry[0] > now - 300]
        verification_window(
            now,
            [
                ("当前账号的私钥", [t for t, user in self.key_attempts if user == owner.user_id], 8),
                ("服务器的私钥", [t for t, _ in self.key_attempts], 64),
            ],
        )
        self.key_attempts.append((now, owner.user_id))
        async with self.key_workers:
            with self.registry.repo.db() as db:
                self.registry.require_active(db, owner)
            return await asyncio.to_thread(temporary_credential, body)

    def _disconnect_epoch(self, target):
        entry = self.active.get(target)
        if entry:
            return entry.manager.epoch
        recovery = self.recovering.get(target)
        return recovery.epoch if recovery else None

    def status(self, owner, target):
        with self.registry.repo.db() as db:
            self.registry.require_active(db, owner)
            binding = self.registry.view(self.registry.owned_ssh(db, owner, target))
            row = latest_attempt(db, target)
            policy = durable.read(db, owner, target)
            pending = durable.import_pending(db, owner, target)
            verified = db.execute(
                "SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?", (target,)
            ).fetchone()[0]
        error = row["error_code"] if row else None
        phase = self.connection_phase(owner, target, error)
        if (
            pending
            and phase == connection_policy.ConnectionPhase.OFFLINE
            and (not policy or policy["policy"] != "disabled")
        ):
            error = "import_verification_required"
        progress = None
        if phase == connection_policy.ConnectionPhase.WAITING_TO_RECOVER:
            progress = "waiting"
        elif phase == connection_policy.ConnectionPhase.VERIFYING:
            progress = getattr(self.active[target].rpc.transport, "progress", None)
        return dict(
            progress=progress,
            binding=binding,
            recoveryPolicy=policy["policy"] if policy else "legacy",
            recoveryRevision=policy["revision"] if policy else 0,
            manuallyDisconnected=error == MANUAL_DISCONNECT,
            targetId=target,
            connectionEpoch=self._disconnect_epoch(target),
            state=phase.public_state,
            operationId=row["operation_id"] if row else None,
            lastVerifiedAt=verified,
            errorCode=None if error == MANUAL_DISCONNECT else error,
        )

    def connection_phase(self, owner, target, error):
        return connection_policy.connection_phase(
            owner, error, self.active.get(target), self.recovering.get(target)
        )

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
            if row["connectionState"] == "online":
                row["terminalRestricted"] = self.active[row["id"]].terminal_restricted
            if not row["manageable"]:
                row["lastVerifiedAt"] = None
        return rows

    def _at_capacity(self):
        return connection_policy.at_capacity(self.active, self.enrolling)

    def restore_after_login(self, owner, directory: Path):
        """One bounded pass after authentication or an owner-bound workspace subscription.

        Only existing, previously verified owner bindings can be restored. The
        regular transport startup rechecks the current device, target, pin and
        credential generation, and its asynchronous verification remains the
        authority for publishing the target's catalog.
        """
        repo = self.registry.repo
        try:
            with repo.db() as db:
                self.registry.require_active(db, owner)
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
            if self._at_capacity():
                break
            if not self.schedule_extended(owner, target):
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
        manager = SessionManager()
        client = TargetAppServer if isinstance(transport, HistoryTransportFactory) else AppServer
        rpc = client(transport, manager.event)
        manager.rpc = rpc
        return manager, rpc

    async def pending_restore(self, target):
        """Observe an independent login/WSS restore. Never start SSH from a GET."""
        entry = self.active.get(target)
        if entry is not None or self.closing or monotonic() >= self.startup_until:
            return entry
        if len(self.startup_reads) >= 32 or list(self.startup_reads.values()).count(target) >= 4:
            return None
        waiter = asyncio.get_running_loop().create_future()
        self.startup_reads[waiter] = target
        try:
            return await waiter
        finally:
            del self.startup_reads[waiter]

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

        def disconnected():
            if self.active.get(target) is entry:
                self.on_connection_lost(target)

        def deleted(ident):
            if (
                self.active.get(target) is entry
                and entry.online
                and manager.synchronized
                and not entry.rpc.closed.is_set()
            ):
                self.on_thread_deleted(target, ident)

        manager.on_disconnect = disconnected
        manager.on_notice = lambda *args: self.on_notice(entry, *args)
        manager.on_thread_deleted = deleted
        if self.thread_store:
            self.thread_store.scope(entry)
            manager.restore_dismissals = lambda state: self.thread_store.restore_dismissals(entry, state)

            def plan(state):
                if (
                    self.active.get(target) is entry
                    and entry.online
                    and manager.synchronized
                    and not entry.rpc.closed.is_set()
                ):
                    self.thread_store.plans.observe(entry, state)

            manager.on_plan = plan
        if entry.online:
            manager.connected = manager.synchronized = True
        self.active[target] = entry
        for waiter, wanted in self.startup_reads.items():
            if target == wanted and not waiter.done():
                waiter.set_result(entry)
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
                self.registry.require_active(db, owner)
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
            if self._at_capacity():
                raise capacity_error()
            # Recovery IDs are server-generated; Web connect operations are UUIDs.
            if recovery and recovery.generation:
                current = durable.read(db, owner, target)
                if (
                    not current
                    or current["generation"] != recovery.generation
                    or current["operation_id"] != recovery_after[0]
                    or current["next_at"] is None
                    or current["next_at"] > time()
                ):
                    raise Conflict("恢复计划已变化。")
                durable.update(db, owner, target, "operation_id=?,step=step+1,next_at=NULL", operation)
            # Keep the existing user-initiated budget independent of recovery.
            recovering = saved_restore == "recovery"
            limit = len(RECOVERY_OFFSETS) if recovering else 4
            now = time()
            attempts = db.execute(
                """SELECT created_at FROM connection_attempts WHERE target_id=? AND created_at>?
                AND error_code IS NOT ? AND (operation_id GLOB ?) = ?""",
                (target, now - 300, MANUAL_DISCONNECT, RECOVERY_OPERATION_PREFIX + "*", int(recovering)),
            ).fetchall()
            verification_window(now, [("此 SSH 连接的", [row[0] for row in attempts], limit)])
            db.execute(
                "INSERT INTO connection_attempts(target_id,operation_id,created_at) VALUES (?,?,?)",
                (target, operation, time()),
            )
            # Preserve the last verification and any unresolved manual stop.
            db.execute(
                """DELETE FROM connection_attempts WHERE target_id=? AND created_at<? AND
                rowid NOT IN (SELECT rowid FROM connection_attempts WHERE target_id=? AND
                (verified_at IS NOT NULL OR error_code=?) ORDER BY rowid DESC LIMIT 1) AND
                (verified_at IS NULL OR verified_at < (SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?))""",
                (target, time() - 86400, target, MANUAL_DISCONNECT, target),
            )

        checks = 0

        def authorize_start():
            nonlocal checks
            if (
                self.closing
                or self.active.get(target) is not entry
                or entry.task.cancelling()
                or entry.online
            ):
                raise PermissionError("Connection no longer active")
            self.permitted(entry)
            try:
                current = self.registry.resolve(owner, target, saved_restore=saved_restore)
            except Conflict:
                raise PermissionError("Binding changed") from None
            if current != binding:
                raise PermissionError("Binding changed")

            if recovery:
                # Both platform adapters check before and after the single fixed
                # start. Commit the claim before any bytes of that command leave.
                with self.registry.repo.db(write=True) as db:
                    state = durable.read(db, owner, target)
                    if (
                        not state
                        or state["generation"] != recovery.generation
                        or state["operation_id"] != operation
                        or state["start_claimed"] != checks
                        or not self.is_latest_failure(db, target, operation, None)
                    ):
                        raise PermissionError("Recovery changed")
                    if checks == 0:
                        durable.update(db, owner, target, "start_claimed=1")
                    checks += 1

        allow_start = not recovery or (recovery.generation and not current["start_claimed"])
        manager, rpc = self._new_session(
            binding, credential, authorize_start=authorize_start if allow_start else None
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
            terminal_restricted=self.registry.terminal_restricted(binding, owner),
            recovery=recovery,
            automatic=saved_restore in ("automatic", "recovery"),
        )
        self._publish_connection(entry)
        pending = self.recovering.pop(target, None)
        if pending and pending.task is not asyncio.current_task():
            pending.task.cancel()

    async def enroll(self, owner, binding, label, credential, operation, *, remember=None):
        """Verify a deployment-pinned, fixed socket, before persisting its owner binding."""
        socket_id = self.registry.check_enrollment(owner, binding)
        host = self.registry.canonical_key(binding)
        reservation = (
            ("inventory", socket_id)
            if socket_id
            else (owner.workspace_id, owner.user_id, host, binding.socket_path)
        )
        now = monotonic()
        self.enrollment_attempts = [x for x in self.enrollment_attempts if x[0] > now - 300]
        if reservation in self.enrolling:
            raise ConnectionLimit("此 SSH 连接正在验证，请等待本次验证完成。")
        if self._at_capacity():
            raise capacity_error()
        verification_window(
            now,
            [
                (
                    "当前账号的新增连接",
                    [t for t, user, _ in self.enrollment_attempts if user == owner.user_id],
                    4,
                ),
                ("此 SSH 主机的", [t for t, _, key in self.enrollment_attempts if key == host], 12),
                ("服务器的新增连接", [t for t, _, _ in self.enrollment_attempts], 120),
            ],
        )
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
                catalog_empty = await self.verify_catalog(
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
                terminal_restricted=self.registry.terminal_restricted(binding, owner),
            )
            self._publish_connection(entry)
            published = True
            return target, catalog_empty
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
                rows, cursor = catalog_page(page)
            except InvalidNativeResponse:
                raise TransportFailure("codex_catalog_rejected", retryable=False) from None
            if rpc.closed.is_set():
                raise TransportFailure(VERIFIED_TRANSPORT_LOST, retryable=True)
            if epoch == manager.epoch:
                # Only the verified account's terminal empty page proves absence.
                if manager.allowlist and "includedThreadIds" not in params:
                    return None
                return False if rows else (True if cursor is None else None)
        raise TransportFailure("codex_account_changed", retryable=False)

    def permitted(self, entry):
        connection_policy.require_permitted(self.registry, entry)

    def resume_recovery(self):
        with self.registry.repo.db() as db:
            rows = db.execute("""SELECT user_id,workspace_id,target_id FROM target_recovery
            WHERE policy='enabled' AND operation_id IS NOT NULL""").fetchall()
            for row in rows:
                owner = connection_policy.live_owner(db, row["user_id"], row["workspace_id"])
                if owner:
                    self.schedule_extended(owner, row["target_id"])

    def schedule_extended(self, owner, target, *, stable=False):
        if self.closing or target in self.active or target in self.recovering:
            return True
        try:
            with self.registry.repo.db() as db:
                row = durable.read(db, owner, target)
                if not row or row["policy"] == "legacy":
                    return False
                if row["policy"] != "enabled" or not row["operation_id"]:
                    return True
                owner = connection_policy.active_owner(db, owner)
                latest = latest_attempt(db, target)
                if not owner or not latest or latest["operation_id"] != row["operation_id"]:
                    return True
                revisions = self.saved_restore_revisions(db, owner, target, mode="recovery")
                if revisions != (row["password_revision"], row["key_revision"]):
                    return True
            binding = self.registry.resolve(owner, target, saved_restore="recovery")
            with self.registry.repo.db(write=True) as db:
                generation, delay = durable.prepare(db, owner, target, row, time(), RECOVERY_OFFSETS, stable)
            plan = RecoveryPlan(binding, *revisions, (monotonic() + delay,), generation)
            task = asyncio.create_task(
                self.recover_verified_loss(target, owner, latest["operation_id"], latest["error_code"], plan)
            )
            self.recovering[target] = RecoveryAttempt(owner, task)
        except (Conflict, PermissionError, KeyError, sqlite3.Error):
            return True
        return True

    def schedule_recovery(self, entry, decision: RecoveryDecision, lost_at):
        if self.closing or entry.target in self.recovering:
            return
        if self.schedule_extended(entry.owner, entry.target, stable=decision.stable):
            return
        error, plan = decision.error, decision.plan
        try:
            with self.registry.repo.db() as db:
                if not self.is_latest_failure(db, entry.target, entry.operation, error):
                    return
                owner = connection_policy.active_owner(db, entry.owner)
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
        task = asyncio.create_task(
            self.recover_verified_loss(entry.target, entry.owner, entry.operation, error, plan)
        )
        self.recovering[entry.target] = RecoveryAttempt(entry.owner, task)
        log.debug("Scheduled recovery of a previously verified SSH connection")

    @staticmethod
    def is_latest_failure(db, target, operation, error):
        row = latest_attempt(db, target)
        return row is not None and row["operation_id"] == operation and row["error_code"] == error

    async def recover_verified_loss(self, target, previous, operation, error, plan):
        delay, remaining = plan.next_attempt(monotonic())
        try:
            await asyncio.sleep(delay)
            if self.closing or target in self.active:
                return
            with self.registry.repo.db() as db:
                if not self.is_latest_failure(db, target, operation, error):
                    return
                owner = connection_policy.active_owner(db, previous)
            if owner:
                self.start_saved(
                    owner,
                    target,
                    self.registry.repo.path.parent,
                    f"{RECOVERY_OPERATION_PREFIX}{uuid4()}",
                    "recovery",
                    recovery=remaining,
                    recovery_after=(operation, error),
                )
        except ConnectionLimit:
            if plan.generation and owner and not self.closing:
                with self.registry.repo.db(write=True) as db:
                    durable.update(db, owner, target, "next_at=?", time() + 30)
                self.recovering.pop(target, None)
                self.schedule_extended(owner, target)
        except (Conflict, PermissionError, KeyError, sqlite3.Error):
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
        with self.registry.repo.db() as db:
            policy = durable.read(db, entry.owner, entry.target)
            binding = self.registry.owned_ssh(db, entry.owner, entry.target)
            pending = durable.import_pending(db, entry.owner, entry.target)
        if pending or (policy and policy["policy"] == "enabled"):
            proof = await durable.digest(entry, binding["id"])
            if entry.automatic and (pending or proof != policy["binding_digest"]):
                raise TransportFailure("codex_account_changed", retryable=False)
            self.permitted(entry)
        if entry.recovery:
            # Catalog and account reads yield to policy and host-pin changes.
            # Re-resolve the same fixed endpoint before making it visible.
            try:
                current_binding = self.registry.resolve(entry.owner, entry.target, saved_restore="recovery")
            except Conflict:
                raise TransportFailure("ssh_host_identity", retryable=False) from None
            if current_binding != entry.recovery.binding:
                raise TransportFailure("ssh_host_identity", retryable=False)
            if self.closing or self.active.get(entry.target) is not entry or entry.task.cancelling():
                raise PermissionError("Recovery no longer active")
        with self.registry.repo.db(write=True) as db:
            self.registry.require_active(db, entry.owner)
            self.registry.owned(db, entry.owner, entry.target)
            current = durable.read(db, entry.owner, entry.target)
            if (
                entry.recovery
                and entry.recovery.generation
                and (
                    not current
                    or current["generation"] != entry.recovery.generation
                    or current["operation_id"] != entry.operation
                    or not self.is_latest_failure(db, entry.target, entry.operation, None)
                )
            ):
                raise Conflict("恢复计划已变化。")
            if entry.candidate_id:
                CredentialVault.promote(db, entry.target, entry.candidate_id, entry.key_revision)
            if entry.password_save:
                CredentialVault.commit_password(db, entry.owner, entry.target, entry.password_save)
            db.execute(
                "UPDATE connection_attempts SET verified_at=? WHERE target_id=? AND operation_id=?",
                (time(), entry.target, entry.operation),
            )
            extended = policy and policy["policy"] == "enabled"
            if extended and (not current or current["revision"] != policy["revision"]):
                raise Conflict("恢复策略已变化。")
            if not entry.automatic and (pending or extended):
                revisions = self.saved_restore_revisions(db, entry.owner, entry.target, mode="explicit")
                password = entry.password_save.revision if entry.password_save else entry.password_revision
                # A one-off password cannot validate a different saved credential.
                if (
                    pending
                    and (password or entry.key_revision)
                    and revisions == (password, entry.key_revision)
                ):
                    db.execute(
                        "DELETE FROM restore_connection_checks WHERE " + durable.SCOPE,
                        durable.scope(entry.owner, entry.target),
                    )
                if extended:
                    # Explicit verification never transfers extended authority
                    # to a different account, binding or credential revision.
                    if proof == policy["binding_digest"] and revisions == (
                        policy["password_revision"],
                        policy["key_revision"],
                    ):
                        durable.update(
                            db,
                            entry.owner,
                            entry.target,
                            "operation_id=?,generation=NULL,step=0,next_at=NULL,start_claimed=0",
                            entry.operation,
                        )
                    else:
                        durable.update(db, entry.owner, entry.target, "operation_id=NULL")
        entry.password_save = None
        entry.password_revision = None
        if entry.candidate_id:
            entry.candidate_id = None
            self.registry.repo.audit(entry.owner, "credential.rotate", "success", entry.target)
        entry.online = entry.manager.connected = entry.manager.synchronized = True
        entry.verified_since = monotonic()
        entry.verification_done.set()

    async def _serve(self, entry, *, already_verified=False):
        verification = None if already_verified else asyncio.create_task(self._verify(entry))
        closed = None
        error = None
        epoch = entry.manager.epoch
        retryable = False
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
            decision = connection_policy.recovery_decision(
                error,
                retryable=retryable,
                online=entry.online,
                verified_since=entry.verified_since,
                lost_at=lost_at,
                plan=entry.recovery,
            )
            if closed:
                closed.cancel()
                await asyncio.gather(closed, return_exceptions=True)
            if verification:
                verification.cancel()
                await asyncio.gather(verification, return_exceptions=True)
            await self._retire(entry, decision, lost_at)

    async def _retire(self, entry, decision: RecoveryDecision, lost_at):
        entry.verification_done.set()
        error = decision.error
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
                    if not decision.retry and error != "authorization_changed":
                        durable.update(db, entry.owner, entry.target, "operation_id=NULL,next_at=NULL")
                self.registry.repo.audit(entry.owner, "target.connect", error, entry.target)
            cleaned = True
        finally:
            if self.active.get(entry.target) is entry:
                self.active.pop(entry.target, None)
                if decision.retry and cleaned and entry.task and not entry.task.cancelling():
                    self.schedule_recovery(entry, decision, lost_at)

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

    async def disconnect(self, owner, target, expected_epoch=None):
        repo = self.registry.repo
        with repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned_ssh(db, owner, target)
            # No await between this check, recording the manual stop and
            # capturing both objects in stop() on the owning event loop.
            if expected_epoch is not None and self._disconnect_epoch(target) != expected_epoch:
                raise Conflict("连接已变化，请刷新后重新确认。")
            durable.update(db, owner, target, "operation_id=NULL,next_at=NULL")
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
        if self.thread_cleanup:
            await self.thread_cleanup.drain()
        if self.thread_store:
            await self.thread_store.plans.drain()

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
