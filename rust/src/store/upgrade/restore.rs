//! Restore only into an empty private stage. The source is never opened here.
use super::{DB_FILE, SCHEMA, backup, check_integrity, idle, key_status, migrations};
use crate::store::{id, now};
use anyhow::{Result, ensure};
use sqlx::{
    Connection, SqliteConnection,
    sqlite::{SqliteConnectOptions, SqliteSynchronous},
};
use std::path::Path;

pub(in crate::store) async fn check_original(
    db: &mut SqliteConnection,
    schema: i64,
    keys: &backup::Keys,
) -> Result<()> {
    migrations::verify_legacy(db, schema).await?;
    let columns: Vec<String> = sqlx::query_scalar(
        "SELECT name FROM pragma_table_xinfo('restore_checkpoint') ORDER BY cid",
    )
    .fetch_all(&mut *db)
    .await?;
    ensure!(
        columns.is_empty() || columns == ["id", "checkpoint", "state"],
        "Invalid legacy recovery checkpoint"
    );
    // Includes application id, previous release, integrity, administrator,
    // foreign keys, vault rotation and authenticated browser-session material.
    backup::inspect_connection(db, schema, keys, None).await?;
    ensure!(
        schema < 16 || sqlx::query("SELECT 1 FROM vault_manifest WHERE pending_nonce IS NOT NULL OR pending_check IS NOT NULL")
            .fetch_optional(db).await?.is_none(),
        "Incomplete vault key rotation"
    );
    Ok(())
}

async fn migrate(
    db: &mut SqliteConnection,
    keys: &backup::Keys,
    schema: i64,
    checkpoint: Option<&str>,
) -> Result<()> {
    check_original(db, schema, keys).await?;
    let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
    keys.restore_vault(&mut tx, schema).await?;
    if let Some(checkpoint) = checkpoint {
        if schema < SCHEMA {
            idle(&mut tx).await?;
            migrations::upgrade_copy(&mut tx, schema).await?;
        } else {
            // Current Python imports recover pending writes as unknown.
            ensure!(schema == SCHEMA, "Invalid recovery schema");
        }
        quarantine(&mut tx, SCHEMA, checkpoint, keys).await?;
    }
    tx.commit().await?;
    Ok(())
}

/// Both prepare-upgrade and direct recovery invalidate the same local
/// authority. Only the former refuses unresolved operations before backup.
pub(in crate::store) async fn quarantine(
    tx: &mut SqliteConnection,
    schema: i64,
    checkpoint: &str,
    keys: &backup::Keys,
) -> Result<()> {
    sqlx::query("UPDATE devices SET revoked_at=? WHERE revoked_at IS NULL")
        .bind(now())
        .execute(&mut *tx)
        .await?;
    // Revocation also fires the original push and revocation-ledger triggers.
    if schema >= 20 {
        sqlx::query("DELETE FROM account_recovery")
            .execute(&mut *tx)
            .await?;
    }
    sqlx::raw_sql(
        "DELETE FROM web_sessions;
         DELETE FROM central_push_subscriptions;
         DELETE FROM candidate_credentials;
         DELETE FROM account_tickets;
         CREATE TABLE IF NOT EXISTS restore_checkpoint (
            id INTEGER PRIMARY KEY CHECK(id=1),checkpoint TEXT NOT NULL,state TEXT NOT NULL
            CHECK(state IN ('isolated','released')));",
    )
    .execute(&mut *tx)
    .await?;
    sqlx::query(
        "INSERT OR REPLACE INTO restore_checkpoint(id,checkpoint,state) VALUES(1,?,'isolated')",
    )
    .bind(checkpoint)
    .execute(&mut *tx)
    .await?;
    sqlx::query(
        "UPDATE central_operations SET state='unknown',updated_at=?
         WHERE state IN ('submitting','awaiting_confirmation')",
    )
    .bind(now())
    .execute(&mut *tx)
    .await?;
    validate_isolated(tx, schema, checkpoint, keys).await
}

pub(in crate::store) async fn validate_isolated(
    db: &mut SqliteConnection,
    schema: i64,
    checkpoint: &str,
    keys: &backup::Keys,
) -> Result<()> {
    // Store::check_schema intentionally refuses an isolated image. Keep its
    // serving policy intact and verify the committed quarantine explicitly.
    let isolated: bool = sqlx::query_scalar(
        "SELECT (SELECT user_version FROM pragma_user_version)=?
         AND (SELECT application_id FROM pragma_application_id)=0x43524332
         AND (SELECT count(*) FROM restore_checkpoint)=1
         AND EXISTS(SELECT 1 FROM restore_checkpoint WHERE id=1 AND checkpoint=? AND state='isolated')
         AND EXISTS(SELECT 1 FROM users WHERE enabled=1 AND departed_at IS NULL AND platform_role='admin')
         AND NOT EXISTS(SELECT 1 FROM devices WHERE revoked_at IS NULL)
         AND NOT EXISTS(SELECT 1 FROM web_sessions)
         AND NOT EXISTS(SELECT 1 FROM central_push_subscriptions)
         AND NOT EXISTS(SELECT 1 FROM candidate_credentials)
         AND NOT EXISTS(SELECT 1 FROM account_tickets)",
    ).bind(schema).bind(checkpoint).fetch_one(&mut *db).await?;
    ensure!(
        isolated
            && (schema < 20
                || sqlx::query("SELECT 1 FROM account_recovery LIMIT 1")
                    .fetch_optional(&mut *db)
                    .await?
                    .is_none()),
        "Invalid isolated recovery database"
    );
    idle(db).await?;
    check_integrity(db).await?;
    ensure!(
        sqlx::query("PRAGMA foreign_key_check")
            .fetch_optional(&mut *db)
            .await?
            .is_none(),
        "Invalid restored database references"
    );
    let status = key_status::inspect(db, schema).await?;
    ensure!(
        status.pending_version.is_none(),
        "Pending vault key rotation"
    );
    keys.authenticate_session(db, status.web_session_version)
        .await?;
    keys.authenticate_vault(db, schema).await
}

pub(super) async fn copy(
    archive: &Path,
    verified: &backup::Verified,
    root: &Path,
    upgrade: bool,
) -> Result<()> {
    let keys = verified.restore_legacy(archive, root)?;
    let path = root.join(DB_FILE);
    key_status::standalone(&path)?;
    let options = SqliteConnectOptions::new()
        .filename(&path)
        .create_if_missing(false)
        .foreign_keys(true)
        .synchronous(SqliteSynchronous::Full)
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    let mut db = SqliteConnection::connect_with(&options).await?;
    let checkpoint = upgrade.then(id);
    let result = migrate(&mut db, &keys, verified.schema(), checkpoint.as_deref()).await;
    db.close().await?;
    result?;

    let mut db = key_status::open(&path).await?;
    let result = if let Some(token) = &checkpoint {
        validate_isolated(&mut db, SCHEMA, token, &keys).await
    } else {
        backup::inspect_connection(&mut db, verified.schema(), &keys, None).await
    };
    db.close().await?;
    result?;
    if upgrade {
        verified.restore_recovery_key(root)?;
    }
    Ok(())
}
