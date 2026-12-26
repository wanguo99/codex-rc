"""Count durable operation IDs, including reserved batch members, per target."""

CAPACITY = 10_000


def operation_usage(db, target=None):
    """Return one target's usage, or the busiest target for an audit snapshot."""
    where = " WHERE target_id=:target" if target is not None else ""
    counts = f"SELECT target_id, COUNT(*) AS n FROM central_operations{where} GROUP BY target_id"
    # The read-only audit CLI can inspect stores from before batch support.
    # Live admission must always have the batch ledger and fail if it is missing.
    if (
        target is not None
        or db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='central_batch_members'"
        ).fetchone()
    ):
        # Admission and the operation insert commit together. Only unadmitted
        # pending, skipped and rejected members need an additional slot.
        counts += f""" UNION ALL SELECT target_id, COUNT(*) FROM central_batch_members
                      WHERE decision!='admitted' {"AND target_id=:target" if target is not None else ""}
                      GROUP BY target_id"""
    return db.execute(
        f"SELECT COALESCE(MAX(used),0) FROM (SELECT SUM(n) AS used FROM ({counts}) GROUP BY target_id)",
        {"target": target},
    ).fetchone()[0]
