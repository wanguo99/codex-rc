//! Explicit offline recovery only. The normal service and prepare-upgrade
//! cannot enter this write path. No decision from a previous preview is trusted.
use super::{
    Changes, Conflicts, Layout, compare_history, layout, reader, reconcile_targets,
    reconcile_users, same_row, staged_rows,
};
use crate::store::{backup, check_integrity, key_status, migrations, platform};
use anyhow::{Context, Result, anyhow, ensure};
use serde_json::{Value, json};
use sqlx::{
    Connection, SqliteConnection,
    sqlite::{SqliteConnectOptions, SqliteSynchronous},
};
use std::{io, path::Path, time::Duration};

mod edits;
mod guards;
mod ledger;
#[cfg(test)]
mod tests;

pub(super) use edits::Edits;
use guards::{Pair, Profile};

/// Both inputs are explicit state directories. A nonempty conflicts array is a
/// reportable refusal (CLI exit 1), never permission to activate the copy.
pub(crate) async fn run(source: &Path, staged: &Path, apply: bool) -> Result<Value> {
    reconcile(source, staged, apply).await.map_err(|error| {
        if error.is::<sqlx::Error>() || error.is::<io::Error>() {
            anyhow!("Cannot reconcile private recovery databases")
        } else {
            error
        }
    })
}

async fn open(profile: &Profile, apply: bool) -> Result<SqliteConnection> {
    if !apply {
        return reader(&profile.db).await;
    }
    // Do not repair a hot journal or checkpoint an abandoned writer.
    key_status::standalone(&profile.db)?;
    let options = SqliteConnectOptions::new()
        .filename(&profile.db)
        .create_if_missing(false)
        .busy_timeout(Duration::from_millis(500))
        .foreign_keys(true)
        .synchronous(SqliteSynchronous::Full)
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    Ok(SqliteConnection::connect_with(&options).await?)
}

async fn reconcile(source: &Path, staged: &Path, apply: bool) -> Result<Value> {
    platform::require_user()?;
    let pair = Pair::lock(source, staged)?;
    pair.staged.check_personal().await?;
    let mut current = open(&pair.source, apply).await?;
    let mut restored = open(&pair.staged, apply).await?;
    let result = locked(&pair, &mut current, &mut restored, apply).await;
    // Wait for transaction rollback and SQLite handles before dropping locks.
    let (src, dst) = tokio::join!(current.close(), restored.close());
    src?;
    dst?;
    result
}

async fn locked(
    pair: &Pair,
    current: &mut SqliteConnection,
    restored: &mut SqliteConnection,
    apply: bool,
) -> Result<Value> {
    if apply {
        let journal: String = sqlx::query_scalar("PRAGMA journal_mode")
            .fetch_one(&mut *restored)
            .await?;
        ensure!(
            journal.eq_ignore_ascii_case("delete"),
            "Recovery requires a standalone rollback journal"
        );
    }
    let begin = if apply { "BEGIN IMMEDIATE" } else { "BEGIN" };
    let mut src = current.begin_with(begin).await?;
    if apply {
        // Reserve the writer slot for the full decision, including the staged
        // commit. There is no writable statement or commit on the authority.
        sqlx::query("PRAGMA query_only=ON")
            .execute(&mut *src)
            .await?;
    }
    let mut dst = restored.begin_with(begin).await?;
    let decision = decide(pair, &mut src, &mut dst, apply).await?;
    let report = finish(pair, dst, decision).await?;
    src.rollback().await?;
    Ok(report)
}

enum Decision {
    KeepIsolated(Value),
    Release(Value),
}

async fn finish(
    pair: &Pair,
    dst: sqlx::Transaction<'_, sqlx::Sqlite>,
    decision: Decision,
) -> Result<Value> {
    match decision {
        Decision::KeepIsolated(report) => {
            dst.rollback().await?;
            pair.check_preview()?;
            Ok(report)
        }
        Decision::Release(mut report) => {
            // The conditional checkpoint change is still private to this
            // transaction. Drop rolls it back on any final binding failure.
            pair.check()?;
            dst.commit().await?;
            report["authorization"] = json!("released");
            Ok(report)
        }
    }
}

async fn validate(db: &mut SqliteConnection, state: &Layout, profile: &Profile) -> Result<()> {
    migrations::verify_legacy(db, state.version).await?;
    check_integrity(db).await?;
    ensure!(
        sqlx::query("PRAGMA foreign_key_check")
            .fetch_optional(&mut *db)
            .await?
            .is_none(),
        "Invalid recovery references"
    );
    let admin: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM users u JOIN workspaces w ON w.owner_id=u.id
         JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id AND m.role='owner'
         WHERE u.enabled=1 AND u.platform_role='admin' AND u.departed_at IS NULL)
         AND NOT EXISTS(SELECT 1 FROM users WHERE enabled=1 AND departed_at IS NOT NULL)",
    )
    .fetch_one(&mut *db)
    .await?;
    ensure!(admin, "Missing active recovery administrator");
    if state.state.is_some() {
        let fields: Vec<String> = sqlx::query_scalar(
            "SELECT name FROM pragma_table_xinfo('restore_checkpoint') ORDER BY cid",
        )
        .fetch_all(&mut *db)
        .await?;
        ensure!(
            fields == ["id", "checkpoint", "state"]
                && sqlx::query("PRAGMA foreign_key_list(restore_checkpoint)")
                    .fetch_optional(&mut *db)
                    .await?
                    .is_none(),
            "Invalid recovery checkpoint"
        );
    }
    let status = key_status::inspect(db, state.version).await?;
    ensure!(status.pending_version.is_none()
        && sqlx::query("SELECT 1 FROM vault_manifest WHERE pending_nonce IS NOT NULL OR pending_check IS NOT NULL")
            .fetch_optional(&mut *db).await?.is_none(), "Incomplete vault rotation");
    profile
        .keys
        .authenticate_session(db, status.web_session_version)
        .await?;
    profile.keys.authenticate_vault(db, state.version).await?;
    ledger::validate(db).await
}

async fn checkpoint(db: &mut SqliteConnection, state: &str) -> Result<String> {
    sqlx::query_scalar(
        "SELECT checkpoint FROM restore_checkpoint WHERE id=1 AND state COLLATE BINARY=?
         AND typeof(checkpoint)='text' AND length(trim(checkpoint))>0
         AND (SELECT count(*) FROM restore_checkpoint)=1",
    )
    .bind(state)
    .fetch_optional(db)
    .await?
    .context("Recovery checkpoint changed")
}

async fn compare(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    source: &Layout,
    staged: &Layout,
) -> Result<(Changes, Conflicts)> {
    let mut conflicts = Conflicts::new();
    let mut changes = Changes {
        edits: Some(Edits::default()),
        ..Changes::default()
    };
    compare_history(src, dst, source, staged, &mut conflicts).await?;
    let blocked = reconcile_users(src, dst, &mut changes, &mut conflicts).await?;
    reconcile_targets(src, dst, &blocked, &mut changes).await?;
    let edits = changes
        .edits
        .as_mut()
        .context("Missing recovery decision")?;
    edits.requests(src, dst, &blocked).await?;
    edits
        .check_scope(src, dst, &blocked, &mut conflicts)
        .await?;
    let devices: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM devices WHERE revoked_at IS NULL)
            OR EXISTS(SELECT 1 FROM central_push_subscriptions)",
    )
    .fetch_one(&mut *dst)
    .await?;
    if devices {
        conflicts.insert("restored_devices_active");
    }
    let pending:bool=sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM candidate_credentials)
            OR EXISTS(SELECT 1 FROM account_tickets)
            OR EXISTS(SELECT 1 FROM central_operations WHERE state IN ('submitting','awaiting_confirmation'))"
    ).fetch_one(&mut *dst).await?;
    ensure!(
        !pending
            && (staged.version < 20
                || sqlx::query("SELECT 1 FROM account_recovery LIMIT 1")
                    .fetch_optional(&mut *dst)
                    .await?
                    .is_none()),
        "Restored state still contains pending authority"
    );
    Ok((changes, conflicts))
}

async fn decide(
    pair: &Pair,
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    apply: bool,
) -> Result<Decision> {
    // Both transactions now hold their SQLite locks. Confirm the image
    // observed before opening either handle still backs this decision.
    pair.check_preview()?;
    let source = layout(src, false).await?;
    let staged = layout(dst, true).await?;
    ensure!(
        staged.state.as_deref() == Some("isolated"),
        "Only an isolated recovery can be reconciled"
    );
    let token = checkpoint(dst, "isolated").await?;
    validate(src, &source, &pair.source).await?;
    validate(dst, &staged, &pair.staged).await?;
    ensure!(
        backup::stream(src).await? == backup::stream(dst).await?,
        "Recovery belongs to another audit stream"
    );
    let (mut changes, mut conflicts) = compare(src, dst, &source, &staged).await?;
    super::compare_import_checks(src, dst, &source, &staged, &mut conflicts).await?;
    let result = json!({"authorization":staged.state,"conflicts":conflicts,"changes":changes});
    if !apply || !conflicts.is_empty() {
        return Ok(Decision::KeepIsolated(result));
    }
    let edits = changes.edits.take().context("Missing recovery decision")?;
    edits.verify_counts(&changes)?;
    let expected = ledger::capture(src, dst).await?;
    edits.apply(dst).await?;
    ledger::merge(dst, expected).await?;
    let (remaining, issues) = compare(src, dst, &source, &staged).await?;
    let outstanding = remaining
        .edits
        .as_ref()
        .context("Missing final recovery decision")?;
    outstanding.verify_counts(&remaining)?;
    ensure!(
        issues.is_empty() && outstanding.empty(),
        "Recovery still has authorization differences"
    );
    validate(dst, &staged, &pair.staged).await?;
    pair.check()?;
    let released = sqlx::query(
        "UPDATE restore_checkpoint SET state='released'
        WHERE id=1 AND checkpoint COLLATE BINARY=? AND state COLLATE BINARY='isolated'",
    )
    .bind(&token)
    .execute(&mut *dst)
    .await?;
    ensure!(
        released.rows_affected() == 1 && checkpoint(dst, "released").await? == token,
        "Recovery release did not update the expected checkpoint"
    );
    ledger::verify(dst, expected).await?;
    Ok(Decision::Release(result))
}
