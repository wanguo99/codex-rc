//! Durable attempt admission. A pending row, not a successful dial, consumes
//! the budget. Only the owner of that row may settle its verification.
use super::{
    Api, App, Fault, Mode, Proof, STALE, Target, User, admission::Slot, auth, authorize, now, rpc,
    targets, vault,
};
use crate::web;
use sqlx::SqliteConnection;
use tokio_util::sync::CancellationToken;

pub(super) struct Pending {
    pub target: Target,
    pub proof: Proof,
    pub mode: Mode,
    pub step: usize,
    pub slot: Slot,
    pub stopped: CancellationToken,
}

pub(super) async fn seen(app: &App, target: &Target, operation: &str) -> Api<bool> {
    if target.operation.as_deref() == Some(operation) {
        return Ok(true);
    }
    Ok(sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM connection_attempts WHERE target_id=? AND operation_id=?)",
    )
    .bind(&target.id)
    .bind(operation)
    .fetch_one(&app.store.db)
    .await?)
}

async fn record(
    db: &mut SqliteConnection,
    target: &str,
    operation: &str,
    recovery: bool,
    time: f64,
) -> Api<()> {
    // IDs of automatic attempts are minted by the server. HTTP operations are UUIDs.
    let limit = if recovery { 5 } else { 4 };
    let blocked: Option<f64> = sqlx::query_scalar(
        "SELECT created_at FROM connection_attempts WHERE target_id=? AND created_at>?
         AND error_code IS NOT 'manual_disconnect' AND (operation_id GLOB 'recovery-*')=?
         ORDER BY created_at DESC,rowid DESC LIMIT 1 OFFSET ?",
    )
    .bind(target)
    .bind(time - 300.)
    .bind(recovery)
    .bind(limit - 1)
    .fetch_optional(&mut *db)
    .await?;
    if let Some(last) = blocked {
        let seconds = (last + 300. - time).ceil().clamp(1., 300.) as usize;
        return Err(vault::verification_limit("此 SSH 连接的", seconds));
    }
    sqlx::query(
        "INSERT INTO connection_attempts(target_id,operation_id,created_at) VALUES (?,?,?)",
    )
    .bind(target)
    .bind(operation)
    .bind(time)
    .execute(&mut *db)
    .await?;
    sqlx::query("DELETE FROM connection_attempts WHERE target_id=? AND created_at<? AND
        rowid NOT IN (SELECT rowid FROM connection_attempts WHERE target_id=? AND
        (verified_at IS NOT NULL OR error_code='manual_disconnect') ORDER BY rowid DESC LIMIT 1) AND
        (verified_at IS NULL OR verified_at < (SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?))")
        .bind(target).bind(time-86400.).bind(target).bind(target).execute(db).await?;
    Ok(())
}

// The status endpoint reports the latest attempt, including a failed explicit
// reconnect. Only a later *verified* connection clears the owner's last stop.
// Use insertion order so late completions and clock changes cannot undo it.
async fn permits_automatic_connection(db: &mut SqliteConnection, target: &str) -> Api<bool> {
    Ok(sqlx::query_scalar::<_, bool>(
        "SELECT verified_at IS NOT NULL AND error_code IS NOT 'manual_disconnect'
         FROM connection_attempts WHERE target_id=?
         AND (verified_at IS NOT NULL OR error_code='manual_disconnect')
         ORDER BY rowid DESC LIMIT 1",
    )
    .bind(target)
    .fetch_optional(db)
    .await?
    .unwrap_or(false))
}

pub(super) async fn admit(
    app: &App,
    user: &User,
    mut target: Target,
    proof: Proof,
    mode: Mode,
    step: usize,
) -> Api<Pending> {
    if app.draining.is_cancelled() || (mode == Mode::Login && !target.can_restore()) {
        return Err(STALE);
    }
    let stopped = app.hub.owner_token(&user.id)?.child_token();
    let previous = if mode == Mode::Explicit {
        target.operation.clone()
    } else {
        None
    };
    authorize(app, user, &target, mode).await?;
    if app.hub.raw(&target.id)?.is_some_and(|l| l.usable()) {
        return Err(STALE);
    }
    let slot = app
        .hub
        .admission
        .reserve(&target, &proof, stopped.clone())?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if mode == Mode::Enroll {
        target.check_enrollment(&mut tx, user).await?;
    } else {
        if targets::lookup(&mut tx, user, &target.id).await? != target {
            return Err(STALE);
        }
        if matches!(mode, Mode::Login | Mode::Retry)
            && !permits_automatic_connection(&mut tx, &target.id).await?
        {
            return Err(STALE);
        }
        proof.check_candidate(&mut tx, &target).await?;
        record(&mut tx, &target.id, &proof.op, mode == Mode::Retry, now()).await?;
        target = targets::lookup(&mut tx, user, &target.id).await?;
        if target.operation.as_ref() != Some(&proof.op) {
            return Err(STALE);
        }
    }
    if matches!(mode, Mode::Enroll | Mode::Explicit) {
        sqlx::query(
            "INSERT INTO audit(user_id,device_id,action,object_id,outcome,operation_id,created_at)
                    VALUES(?,?,'ssh.connect',?,'attempt',?,?)",
        )
        .bind(&user.id)
        .bind(&user.device)
        .bind(&target.id)
        .bind(&proof.op)
        .bind(now())
        .execute(&mut *tx)
        .await?;
    }
    if stopped.is_cancelled() || app.draining.is_cancelled() {
        return Err(STALE);
    }
    tx.commit().await?;
    // The caller still owns submissions. Rejections (including audit or
    // budget failures) must leave the previous owner's retry untouched.
    if let Some(previous) = previous {
        app.hub
            .admission
            .supersede(&target.id, &previous, (&user.id, &user.workspace))?;
    }
    app.hub
        .errors
        .lock()
        .map_err(|_| web::INTERNAL)?
        .remove(&target.id);
    super::wake(&app.hub.changes);
    Ok(Pending {
        target,
        proof,
        mode,
        step,
        slot,
        stopped,
    })
}

pub(super) async fn verified(
    db: &mut SqliteConnection,
    t: &Target,
    operation: &str,
    mode: Mode,
) -> Api<()> {
    if mode == Mode::Enroll {
        return t.attempt(db, operation, None).await;
    }
    let changed = sqlx::query(
        "UPDATE connection_attempts SET verified_at=? WHERE target_id=? AND operation_id=?
         AND verified_at IS NULL AND error_code IS NULL",
    )
    .bind(now())
    .bind(&t.id)
    .bind(operation)
    .execute(db)
    .await?;
    if changed.rows_affected() != 1 {
        return Err(STALE);
    }
    Ok(())
}

pub(super) fn error_code(error: Fault) -> &'static str {
    match error {
        auth::SESSION_CHANGED | web::AUTH | web::MISSING | web::DENIED | STALE => {
            "authorization_changed"
        }
        rpc::ACCOUNT | super::initial::CHANGING => "codex_account_changed",
        rpc::LOST => "codex_connection_lost",
        other if other.1.starts_with("ssh_") || other.1.starts_with("codex_") => other.1,
        _ => "codex_verification",
    }
}

/// Record a failure once on its own operation. Only the latest operation can
/// end durable recovery. Don't clear a paused policy on loss of a Web grant.
pub(super) async fn failed(
    app: &App,
    target: &Target,
    device: Option<&str>,
    error: Fault,
    continuing: bool,
) -> Api<()> {
    let Some(operation) = target.operation.as_deref() else {
        return Ok(());
    };
    if target.manually_offline() {
        return Ok(());
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let code = error_code(error);
    let update = sqlx::query(
        "UPDATE connection_attempts SET error_code=? WHERE target_id=? AND operation_id=?
         AND error_code IS NULL",
    )
    .bind(code)
    .bind(&target.id)
    .bind(operation)
    .execute(&mut *tx)
    .await?;
    if update.rows_affected() == 0 {
        return Ok(());
    }
    if !continuing && code != "authorization_changed" {
        sqlx::query(
            "UPDATE target_recovery SET operation_id=NULL, next_at=NULL, generation=NULL
             WHERE workspace_id=? AND user_id=? AND target_id=? AND ?=(
                SELECT operation_id FROM connection_attempts WHERE target_id=?
                ORDER BY created_at DESC,rowid DESC LIMIT 1)",
        )
        .bind(&target.workspace)
        .bind(&target.owner)
        .bind(&target.id)
        .bind(operation)
        .bind(&target.id)
        .execute(&mut *tx)
        .await?;
    }
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,operation_id,created_at)
         VALUES(?,?,'target.connect',?,?,?,?)",
    )
    .bind(&target.owner)
    .bind(device)
    .bind(&target.id)
    .bind(code)
    .bind(operation)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    super::wake(&app.hub.changes);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::Connection;

    async fn attempts_db() -> SqliteConnection {
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        sqlx::query("CREATE TABLE connection_attempts(target_id TEXT,operation_id TEXT,created_at REAL,verified_at REAL,error_code TEXT,PRIMARY KEY(target_id,operation_id))")
            .execute(&mut db).await.unwrap();
        db
    }

    #[tokio::test]
    async fn only_a_newer_verified_attempt_can_clear_a_manual_stop() -> Api<()> {
        let mut db = attempts_db().await;
        assert!(!permits_automatic_connection(&mut db, "a").await?);
        sqlx::query(
            "INSERT INTO connection_attempts VALUES
             ('a','prior',9,10,NULL),('a','slow',11,NULL,NULL),
             ('a','stop',12,NULL,'manual_disconnect'),('b','other',13,14,NULL)",
        )
        .execute(&mut db)
        .await?;
        sqlx::query("UPDATE connection_attempts SET verified_at=15 WHERE operation_id='slow'")
            .execute(&mut db)
            .await?;
        assert!(!permits_automatic_connection(&mut db, "a").await?);
        assert!(permits_automatic_connection(&mut db, "b").await?);
        // Past the replay window the outstanding intent must survive pruning.
        record(&mut db, "a", "wrong", false, 90_000.).await?;
        sqlx::query("UPDATE connection_attempts SET error_code='ssh_authentication' WHERE operation_id='wrong'")
            .execute(&mut db).await?;
        assert!(!permits_automatic_connection(&mut db, "a").await?);
        record(&mut db, "a", "explicit", false, 90_001.).await?;
        assert!(!permits_automatic_connection(&mut db, "a").await?);
        sqlx::query(
            "UPDATE connection_attempts SET verified_at=90002 WHERE operation_id='explicit'",
        )
        .execute(&mut db)
        .await?;
        assert!(permits_automatic_connection(&mut db, "a").await?);
        Ok(())
    }

    #[tokio::test]
    async fn isolated_windows_count_pending_and_release_at_exact_boundary() {
        let mut db = attempts_db().await;
        for i in 0..5 {
            record(&mut db, "a", &format!("recovery-{i}"), true, 10.)
                .await
                .unwrap();
        }
        assert_eq!(
            record(&mut db, "a", "recovery-denied", true, 11.).await,
            Err(vault::verification_limit("此 SSH 连接的", 299))
        );
        for i in 0..4 {
            record(&mut db, "a", &i.to_string(), false, 20. + i as f64)
                .await
                .unwrap();
        }
        assert_eq!(
            record(&mut db, "a", "denied", false, 319.9).await,
            Err(vault::verification_limit("此 SSH 连接的", 1))
        );
        record(&mut db, "b", "other", false, 30.).await.unwrap();
        record(&mut db, "a", "recovery-ok", true, 310.)
            .await
            .unwrap();
        record(&mut db, "a", "ordinary-ok", false, 320.)
            .await
            .unwrap();
        let total: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM connection_attempts")
            .fetch_one(&mut db)
            .await
            .unwrap();
        assert_eq!(total, 12);
    }
}
