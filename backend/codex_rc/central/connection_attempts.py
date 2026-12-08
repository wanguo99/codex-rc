"""Persisted attempt ordering and recovery eligibility for a target."""

MANUAL_DISCONNECT = "manual_disconnect"
VERIFIED_TRANSPORT_LOST = "codex_connection_lost"


def latest_attempt(db, target):
    return db.execute(
        """SELECT operation_id,created_at,error_code,verified_at FROM connection_attempts
        WHERE target_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1""",
        (target,),
    ).fetchone()


def is_verified_loss(attempt):
    return bool(
        attempt and attempt["verified_at"] is not None and attempt["error_code"] == VERIFIED_TRANSPORT_LOST
    )
