//! Checks for the offline copy, before restore quarantine clears any logins.
//! Only the frozen Python steps perform the persistent data and DDL changes.
use super::{Result, advance, ensure};
use sqlx::{Sqlite, Transaction};

pub(super) async fn migrate(
    copy: &mut Transaction<'_, Sqlite>,
    source: i64,
    target: i64,
) -> Result<()> {
    let db = copy.as_mut();
    if source == 3 {
        // Only v3 can contain approvals without the v4 unique indexes. Keep an
        // independent expectation for every binding, including unclaimed and
        // inactive ones. Only live rows count, globally and ignoring comments.
        sqlx::query(
            "CREATE TEMP TABLE expected_approvals AS
             SELECT a.id, a.target_id, a.enabled, t.status,
                    a.enabled=1 AND (
                        sum(a.enabled) OVER (PARTITION BY a.address,a.port,a.socket_path)>1 OR
                        sum(a.enabled) OVER (PARTITION BY substr(a.host_key,1,80),a.socket_path)>1
                    ) AS ambiguous
             FROM main.approved_bindings a LEFT JOIN main.targets t ON t.id=a.target_id",
        )
        .execute(&mut *db)
        .await?;
    }

    advance(db, source + 1, target).await?;

    if source == 3 {
        let mismatch = sqlx::query(
            "SELECT 1 FROM temp.expected_approvals e
             LEFT JOIN main.approved_bindings a ON a.id=e.id
             LEFT JOIN main.targets t ON t.id=e.target_id
             WHERE a.enabled IS NOT (e.enabled AND NOT e.ambiguous) OR a.target_id IS NOT e.target_id
                OR t.status IS NOT CASE WHEN e.ambiguous AND e.target_id IS NOT NULL
                                        THEN 'disabled' ELSE e.status END
             LIMIT 1",
        )
        .fetch_optional(&mut *db)
        .await?;
        ensure!(
            mismatch.is_none(),
            "Incomplete legacy SSH approval migration"
        );
        sqlx::query("DROP TABLE temp.expected_approvals")
            .execute(&mut *db)
            .await?;
    }
    if source < 24 && target >= 24 {
        // Never infer which of the old devices should own a browser. v24
        // images already have ownership records and must skip this step.
        let reset: bool = sqlx::query_scalar(
            "SELECT NOT EXISTS(SELECT 1 FROM devices WHERE revoked_at IS NULL)
                AND NOT EXISTS(SELECT 1 FROM web_sessions)
                AND NOT EXISTS(SELECT 1 FROM browser_logins)",
        )
        .fetch_one(db)
        .await?;
        ensure!(reset, "Incomplete legacy browser login invalidation");
    }
    Ok(())
}
