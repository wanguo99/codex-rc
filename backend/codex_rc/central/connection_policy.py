"""Connection admission, visible phase, recovery and live owner checks."""

from dataclasses import dataclass, replace
from enum import Enum
from time import time

from .connection_attempts import MANUAL_DISCONNECT, VERIFIED_TRANSPORT_LOST
from .repository import CentralIdentity
from .ssh_connector import ApprovedSSHBinding
from .vault import CredentialVault

RECOVERY_STABLE_SECONDS = 30.0


@dataclass(frozen=True)
class RecoveryPlan:
    binding: ApprovedSSHBinding
    password_revision: str | None
    key_revision: int | None
    deadlines: tuple[float, ...]
    generation: str | None = None

    def next_attempt(self, now: float):
        deadline, *remaining = self.deadlines
        return max(0, deadline - now), replace(self, deadlines=tuple(remaining))


@dataclass(frozen=True)
class RecoveryDecision:
    error: str | None
    retry: bool
    plan: RecoveryPlan | None
    stable: bool


def recovery_decision(error, *, retryable, online, verified_since, lost_at, plan):
    """Classify a loss once, before retiring the connection or checking grants."""
    stable = bool(verified_since and lost_at - verified_since >= RECOVERY_STABLE_SECONDS)
    if not retryable:
        return RecoveryDecision(error, False, None, stable)
    remaining = bool(plan and (plan.deadlines or plan.generation))
    if not online:
        # A failed first verification may only continue an existing round.
        return RecoveryDecision(error, remaining, plan, stable)
    if error == VERIFIED_TRANSPORT_LOST:
        if stable:
            plan = None
        elif plan and not remaining:
            return RecoveryDecision("codex_recovery_exhausted", False, None, stable)
    return RecoveryDecision(error, True, plan, stable)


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


def connection_phase(owner, error, entry, recovery):
    if error == MANUAL_DISCONNECT:
        return ConnectionPhase.MANUALLY_DISCONNECTED
    scope = (owner.user_id, owner.workspace_id)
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
    if (
        recovery
        and (recovery.owner.user_id, recovery.owner.workspace_id) == scope
        and not recovery.task.done()
        and not recovery.task.cancelling()
    ):
        return ConnectionPhase.WAITING_TO_RECOVER
    return ConnectionPhase.FAILED if error else ConnectionPhase.OFFLINE


MAX_CONNECTIONS = 128


def at_capacity(active, enrolling):
    return len(active) + len(enrolling) >= MAX_CONNECTIONS


def require_permitted(registry, entry):
    with registry.repo.db() as db:
        registry.owned(db, entry.owner, entry.target)
        if not entry.online:
            registry.require_active(db, entry.owner)
            if entry.password_revision:
                saved = CredentialVault.password_info(db, entry.target)
                if not saved or saved["revision"] != entry.password_revision:
                    raise PermissionError("Saved SSH password changed")
        else:
            # Another device belonging to this owner can keep using the environment.
            if active_owner(db, entry.owner) is None:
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


def active_owner(db, previous):
    """Select a currently valid device of the SAME owner/workspace.

    Only used internally to maintain an already authorized target. No
    session token or credential is synthesized or exposed.
    """
    return live_owner(db, previous.user_id, previous.workspace_id, previous.device_id)


def live_owner(db, user, workspace, preferred=None):
    row = db.execute(
        """SELECT u.id,u.username,u.platform_role,m.workspace_id,d.id,s.issued_at
        FROM users u JOIN memberships m ON m.user_id=u.id
        JOIN web_sessions s ON s.user_id=u.id
        JOIN devices d ON d.id=s.device_id AND d.user_id=u.id
        WHERE u.id=? AND m.workspace_id=? AND u.enabled=1 AND u.must_change_password=0
        AND d.revoked_at IS NULL AND s.expires_at>?
        ORDER BY (d.id=?) DESC,s.issued_at DESC LIMIT 1""",
        (user, workspace, time(), preferred),
    ).fetchone()
    return CentralIdentity(*row) if row else None
