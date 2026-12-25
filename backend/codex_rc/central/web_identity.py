"""Web session facts and authorization shared by Codex RC entry points."""

from dataclasses import dataclass
from time import time


@dataclass(frozen=True)
class CentralIdentity:
    user_id: str
    username: str
    platform_role: str
    workspace_id: str
    device_id: str
    issued_at: float
    must_change_password: bool = False

    @property
    def binding(self):
        return self.user_id, self.workspace_id, self.device_id, self.platform_role


def authorized_session(conn, identity: CentralIdentity, *, admin=False) -> bool:
    """Recheck the request's exact snapshot inside the caller's transaction."""
    now = time()
    row = conn.execute(
        """SELECT u.platform_role
        FROM users u JOIN memberships m ON m.user_id=u.id
        JOIN devices d ON d.user_id=u.id JOIN web_sessions s ON s.device_id=d.id AND s.user_id=u.id
        WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND m.workspace_id=?
        AND d.id=? AND d.revoked_at IS NULL AND s.expires_at>? AND s.issued_at=?""",
        (identity.user_id, identity.workspace_id, identity.device_id, now, identity.issued_at),
    ).fetchone()
    return bool(row and (not admin or row[0] == "admin"))
