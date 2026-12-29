//! Frozen schema steps for new central images and explicit offline copies.
//! Serving an installed database never calls the offline migration path.
use super::{SCHEMA, SqliteConnection};
use anyhow::{Context, Result, ensure};
use sqlx::Connection;

mod authorization;
#[cfg(test)]
mod legacy_auth;

const STEPS: &str = include_str!("../migrations.sql");
pub(super) const BASE: i64 = 18;

async fn advance(db: &mut SqliteConnection, first: i64, last: i64) -> Result<()> {
    let mut reached = first - 1;
    for block in STEPS.split("\n-- revision ").skip(1) {
        let (number, sql) = block.split_once('\n').context("Invalid migration block")?;
        let version: i64 = number.parse()?;
        if !(first..=last).contains(&version) {
            continue;
        }
        ensure!(version == reached + 1, "Missing migration step");
        // SQLite parses the entire block, including semicolons in triggers.
        sqlx::raw_sql(sql).execute(&mut *db).await?;
        reached = sqlx::query_scalar("PRAGMA user_version")
            .fetch_one(&mut *db)
            .await?;
        ensure!(version == reached, "Migration stamp mismatch");
    }
    ensure!(reached == last, "Incomplete migration set");
    ensure!(
        sqlx::query("PRAGMA foreign_key_check")
            .fetch_optional(&mut *db)
            .await?
            .is_none(),
        "Database relation check failed"
    );
    Ok(())
}

pub(super) async fn initialize(db: &mut SqliteConnection) -> Result<()> {
    let empty: bool = sqlx::query_scalar(
        "SELECT NOT EXISTS(SELECT 1 FROM sqlite_schema) AND
         (SELECT application_id FROM pragma_application_id)=0 AND
         (SELECT user_version FROM pragma_user_version)=0",
    )
    .fetch_one(&mut *db)
    .await?;
    ensure!(empty, "Only a new private image can be initialized");
    advance(db, 1, BASE).await?;
    advance(db, BASE + 1, SCHEMA).await
}

async fn definitions(db: &mut SqliteConnection) -> Result<Vec<(String, String)>> {
    Ok(sqlx::query_as(
        "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL
         AND name NOT GLOB 'sqlite_*'
         AND NOT (type='table' AND name='restore_checkpoint') ORDER BY name",
    )
    .fetch_all(db)
    .await?)
}

/// Verify the archived revision before allowing any trigger to execute on a
/// recovered copy. The optional recovery checkpoint is checked separately.
pub(super) async fn verify_legacy(db: &mut SqliteConnection, version: i64) -> Result<()> {
    ensure!(
        (1..=SCHEMA).contains(&version),
        "Expected a supported legacy schema"
    );
    let mut reference = SqliteConnection::connect("sqlite::memory:").await?;
    advance(&mut reference, 1, version).await?;
    let mut expected = definitions(&mut reference).await?.into_iter().peekable();
    for item in definitions(db).await? {
        if Some(&item) == expected.peek() {
            expected.next();
            continue;
        }
        // Current online snapshots may include extra data tables. They must
        // neither execute triggers nor participate in cascading cleanup.
        ensure!(
            version == SCHEMA
                && item.1.starts_with("CREATE TABLE ")
                && sqlx::query("SELECT 1 FROM pragma_foreign_key_list(?) LIMIT 1")
                    .bind(item.0)
                    .fetch_optional(&mut *db)
                    .await?
                    .is_none(),
            "Unexpected recovery database definitions"
        );
    }
    ensure!(
        expected.next().is_none(),
        "Incomplete recovery database definitions"
    );
    Ok(())
}

/// Direct recovery brings pre-ledger images only to the baseline. An explicit
/// upgrade requires the source revocation ledger, even in a rehearsal.
pub(super) async fn restore_copy(
    db: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    version: i64,
    target: i64,
) -> Result<()> {
    ensure!(
        (target == version.max(BASE) || (version >= BASE && target == SCHEMA))
            && super::Store::check_schema(db, 1).await? == version,
        "Invalid recovery migration"
    );
    if target > version {
        // A failed postcondition must also undo earlier revisions, including
        // their trigger effects, even if the caller keeps its transaction.
        let mut copy = db.as_mut().begin().await?;
        authorization::migrate(&mut copy, version, target).await?;
        // Recheck the resulting DDL, including the exact partial indexes,
        // their expression keys and the immutable approval triggers.
        verify_legacy(&mut copy, target).await?;
        if target == SCHEMA {
            super::Store::verify_layout(&mut copy, true).await?;
        }
        copy.commit().await?;
    } else if target == SCHEMA {
        super::Store::verify_layout(db, true).await?;
    }
    Ok(())
}

/// Only the migration transaction of a verified, disposable copy calls this.
pub(super) async fn upgrade_copy(
    db: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    version: i64,
) -> Result<()> {
    ensure!(
        (21..=24).contains(&version),
        "Unexpected offline upgrade version"
    );
    restore_copy(db, version, SCHEMA).await
}

#[cfg(test)]
pub(super) async fn legacy_fixture(db: &mut SqliteConnection, version: i64) -> Result<()> {
    advance(db, 1, version).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn new_image_matches_frozen_schema_without_adopting_any_existing_store() -> Result<()> {
        let mut db = SqliteConnection::connect("sqlite::memory:").await?;
        let mut reference = SqliteConnection::connect("sqlite::memory:").await?;
        sqlx::raw_sql(include_str!("../schema.sql"))
            .execute(&mut reference)
            .await?;
        let mut tx = db.begin().await?;
        initialize(&mut tx).await?;
        assert_eq!(
            definitions(&mut tx).await?,
            definitions(&mut reference).await?
        );
        assert!(initialize(&mut tx).await.is_err());
        assert_eq!(
            super::super::Store::check_schema(&mut tx, SCHEMA).await?,
            SCHEMA
        );
        tx.rollback().await?;
        assert!(definitions(&mut db).await?.is_empty());
        for statement in [
            "PRAGMA user_version=18",
            "PRAGMA application_id=1",
            "CREATE TABLE unrelated(id)",
        ] {
            let mut tx = db.begin().await?;
            sqlx::query(statement).execute(&mut *tx).await?;
            let before = definitions(&mut tx).await?;
            assert!(initialize(&mut tx).await.is_err());
            assert_eq!(definitions(&mut tx).await?, before);
            tx.rollback().await?;
        }
        Ok(())
    }
}
