//! Preserve both inputs before revocation triggers write local wall-clock
//! timestamps. New local revocations with no recorded time keep the trigger's
//! timestamp. Existing explicit watermarks always take the later input.
use anyhow::{Result, ensure};
use futures_util::TryStreamExt;
use sqlx::SqliteConnection;

pub(super) async fn validate(db: &mut SqliteConnection) -> Result<()> {
    ensure!(
        sqlx::query(
            "SELECT 1 FROM main.revocations WHERE typeof(kind)!='text' OR length(trim(kind))=0
         OR typeof(object_id)!='text' OR length(trim(object_id))=0
         OR typeof(revoked) NOT IN ('real','integer') OR revoked<0 OR revoked>1.7976931348623157e308
         LIMIT 1"
        )
        .fetch_optional(db)
        .await?
        .is_none(),
        "Invalid recovery revocation ledger"
    );
    Ok(())
}

pub(super) async fn capture(src: &mut SqliteConnection, dst: &mut SqliteConnection) -> Result<i64> {
    // temp_store=MEMORY and this connection are private to one transaction.
    sqlx::query(
        "CREATE TEMP TABLE recovery_ledger(kind TEXT NOT NULL,object_id TEXT NOT NULL,
        revoked REAL NOT NULL,PRIMARY KEY(kind,object_id)) WITHOUT ROWID",
    )
    .execute(&mut *dst)
    .await?;
    let original: i64 = sqlx::query_scalar("SELECT count(*) FROM main.revocations")
        .fetch_one(&mut *dst)
        .await?;
    let saved = sqlx::query(
        "INSERT INTO temp.recovery_ledger SELECT kind,object_id,revoked FROM main.revocations",
    )
    .execute(&mut *dst)
    .await?;
    ensure!(
        saved.rows_affected() == original as u64,
        "Incomplete staged revocation ledger"
    );
    let mut rows = sqlx::query_as::<_, (String, String, f64)>(
        "SELECT kind,object_id,revoked FROM main.revocations",
    )
    .fetch(src);
    while let Some((kind, id, at)) = rows.try_next().await? {
        let effect = sqlx::query(
            "INSERT INTO temp.recovery_ledger VALUES(?,?,?)
            ON CONFLICT(kind,object_id) DO UPDATE SET revoked=MAX(revoked,excluded.revoked)",
        )
        .bind(kind)
        .bind(id)
        .bind(at)
        .execute(&mut *dst)
        .await?;
        ensure!(
            effect.rows_affected() == 1,
            "Incomplete source revocation ledger"
        );
    }
    Ok(
        sqlx::query_scalar("SELECT count(*) FROM temp.recovery_ledger")
            .fetch_one(dst)
            .await?,
    )
}

pub(super) async fn merge(dst: &mut SqliteConnection, expected: i64) -> Result<()> {
    let updated = sqlx::query(
        "INSERT INTO main.revocations(kind,object_id,revoked)
         SELECT kind,object_id,revoked FROM temp.recovery_ledger WHERE true
         ON CONFLICT(kind,object_id) DO UPDATE SET revoked=excluded.revoked",
    )
    .execute(&mut *dst)
    .await?;
    ensure!(
        updated.rows_affected() == expected as u64,
        "Incomplete revocation merge"
    );
    verify(dst, expected).await
}

pub(super) async fn verify(dst: &mut SqliteConnection, expected: i64) -> Result<()> {
    let matched: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM temp.recovery_ledger e JOIN main.revocations r
         ON e.kind=r.kind AND e.object_id=r.object_id AND e.revoked=r.revoked",
    )
    .fetch_one(dst)
    .await?;
    ensure!(matched == expected, "Recovery revocation watermark changed");
    Ok(())
}
